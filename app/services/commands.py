import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import Engine, inspect, or_, select, text
from sqlalchemy.orm import Session

from app.db import database
from app.db.commands import AuditRow, Base, CommandRow, LeaseRow
from app.models.protocol import Command, CommandKind, Point, SubmitCommand

TERMINAL = {"SUCCEEDED", "FAILED", "EXPIRED", "CANCELLED"}
ACTIVE = {"QUEUED", "SENT", "ACKED", "EXECUTING"}
OUTCOMES = {
    "completed": "SUCCEEDED",
    "failed": "FAILED",
    "rejected": "FAILED",
    "expired": "EXPIRED",
    "cancelled": "CANCELLED",
}


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Conflict(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class CommandStore:
    def __init__(self, engine: Engine | None = None):
        self.fixed_engine = engine
        self.initialized: Engine | None = None
        self.lock = threading.RLock()

    @property
    def engine(self) -> Engine:
        return self.fixed_engine if self.fixed_engine is not None else database.engine

    def ensure(self) -> None:
        with self.lock:
            if self.initialized is self.engine:
                return
            with self.engine.begin() as connection:
                if self.engine.dialect.name == "postgresql":
                    connection.execute(text("SELECT pg_advisory_xact_lock(482749103)"))
                Base.metadata.create_all(connection)
                if "robot_status" not in {
                    column["name"]
                    for column in inspect(connection).get_columns("fleetlink_commands")
                }:
                    connection.execute(
                        text(
                            "ALTER TABLE fleetlink_commands ADD COLUMN robot_status VARCHAR(16)"
                        )
                    )
                if self.engine.dialect.name == "postgresql":
                    connection.execute(text("""
                        CREATE OR REPLACE FUNCTION fleetlink_audit_immutable()
                        RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN RAISE EXCEPTION 'fleetlink audit is append only'; END;
                        $$
                    """))
                    connection.execute(text("""
                        DO $$ BEGIN
                        IF NOT EXISTS (SELECT 1 FROM pg_trigger
                          WHERE tgname = 'fleetlink_audit_immutable_trigger'
                          AND tgrelid = 'fleetlink_audit'::regclass) THEN
                          CREATE TRIGGER fleetlink_audit_immutable_trigger
                          BEFORE UPDATE OR DELETE ON fleetlink_audit
                          FOR EACH ROW EXECUTE FUNCTION fleetlink_audit_immutable();
                        END IF; END $$
                    """))
                else:
                    for operation in ("UPDATE", "DELETE"):
                        connection.execute(
                            text(
                                f"CREATE TRIGGER IF NOT EXISTS fleetlink_audit_no_{operation.lower()} "
                                f"BEFORE {operation} ON fleetlink_audit "
                                "BEGIN SELECT RAISE(ABORT, 'audit is append only'); END"
                            )
                        )
            self.initialized = self.engine

    def _lease(self, session: Session, robot_id: str) -> LeaseRow:
        # The resource row exists before FOR UPDATE, including the first acquisition race.
        session.execute(
            text(
                "INSERT INTO fleetlink_leases (robot_id) VALUES (:robot_id) "
                "ON CONFLICT (robot_id) DO NOTHING"
            ),
            {"robot_id": robot_id},
        )
        row = session.scalars(
            select(LeaseRow).where(LeaseRow.robot_id == robot_id).with_for_update()
        ).one()
        if row.holder and row.expires_at and utc(row.expires_at) <= datetime.now(UTC):
            self._audit(
                session,
                robot_id,
                row.holder,
                "LEASE_EXPIRED",
                {
                    "lease_id": row.lease_id,
                    "expires_at": utc(row.expires_at).isoformat(),
                },
            )
            row.holder = row.lease_id = None
        return row

    def _audit(
        self,
        session: Session,
        robot_id: str,
        actor: str,
        action: str,
        details: dict,
        command_id: str | None = None,
    ) -> None:
        session.add(
            AuditRow(
                robot_id=robot_id,
                actor=actor,
                action=action,
                at=datetime.now(UTC),
                details=jsonable_encoder(details),
                command_id=command_id,
            )
        )

    def _transition(
        self,
        session: Session,
        row: CommandRow,
        state: str,
        reason: str | None = None,
        actor: str = "gateway",
    ) -> None:
        if row.state in TERMINAL or row.state == state:
            return
        if state not in ACTIVE | TERMINAL:
            raise ValueError("Unknown command state")
        if state == "SUCCEEDED":
            if row.state == "QUEUED":
                self._transition(session, row, "SENT", "SNAPSHOT_RECOVERED", actor)
            if row.state == "SENT":
                self._transition(session, row, "ACKED", reason, actor)
            if row.state == "ACKED":
                self._transition(session, row, "EXECUTING", reason, actor)
        previous = row.state
        row.state, row.reason = state, reason
        self._audit(
            session,
            row.robot_id,
            actor,
            "COMMAND_TRANSITION",
            {"from": previous, "to": state, "reason": reason},
            row.command_id,
        )

    def lease_view(self, row: LeaseRow) -> dict:
        return {
            "robot_id": row.robot_id,
            "lease_id": row.lease_id,
            "holder": row.holder,
            "acquired_at": utc(row.acquired_at) if row.acquired_at else None,
            "expires_at": utc(row.expires_at) if row.expires_at else None,
        }

    def command_view(self, row: CommandRow) -> dict:
        return {
            "command_id": row.command_id,
            "robot_id": row.robot_id,
            "operator_id": row.operator_id,
            "idempotency_key": row.idempotency_key,
            "command": row.kind,
            "target": row.target,
            "state": row.state,
            "issued_at": utc(row.issued_at),
            "expires_at": utc(row.expires_at),
            "attempts": row.attempts,
            "reason": row.reason,
            "robot_status": row.robot_status,
        }

    def lease(
        self,
        robot_id: str,
        operator: str,
        ttl: int,
        release: bool = False,
        presence_id: str | None = None,
    ) -> dict:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            row = self._lease(session, robot_id)
            now = datetime.now(UTC)
            valid = (
                row.holder is not None
                and row.expires_at is not None
                and utc(row.expires_at) > now
            )
            if valid and row.holder != operator:
                raise Conflict("LEASE_HELD", "Another operator holds this robot")
            if release:
                if row.holder != operator:
                    raise Conflict(
                        "LEASE_NOT_HELD", "Operator does not hold this lease"
                    )
                row.expires_at = now
                self._audit(
                    session, robot_id, operator, "LEASE_RELEASED", self.lease_view(row)
                )
                row.holder = row.lease_id = row.presence_id = None
            else:
                action = "LEASE_RENEWED" if valid else "LEASE_ACQUIRED"
                if not valid:
                    row.lease_id, row.acquired_at = str(uuid4()), now
                row.holder, row.expires_at = operator, now + timedelta(seconds=ttl)
                row.presence_id = presence_id
                self._audit(
                    session,
                    robot_id,
                    operator,
                    action,
                    {
                        "lease_id": row.lease_id,
                        "expires_at": row.expires_at.isoformat(),
                    },
                )
            return self.lease_view(row)

    def disconnect_operator(
        self, operator: str, presence_id: str | None = None
    ) -> None:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            robots = list(
                session.scalars(
                    select(LeaseRow.robot_id).where(LeaseRow.holder == operator)
                )
            )
            for robot_id in sorted(robots):
                row = self._lease(session, robot_id)
                if (
                    row.holder == operator
                    and row.presence_id == presence_id
                    and row.expires_at
                    and utc(row.expires_at) > datetime.now(UTC)
                ):
                    row.expires_at = datetime.now(UTC)
                    self._audit(
                        session,
                        robot_id,
                        operator,
                        "OPERATOR_DISCONNECTED",
                        {"lease_id": row.lease_id},
                    )
                    row.holder = row.lease_id = row.presence_id = None

    def submit(self, robot_id: str, operator: str, request: SubmitCommand) -> dict:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            lease = self._lease(session, robot_id)
            now = datetime.now(UTC)
            if (
                lease.holder != operator
                or not lease.expires_at
                or utc(lease.expires_at) <= now
            ):
                raise Conflict("LEASE_REQUIRED", "Acquire a valid control lease")
            previous = session.scalars(
                select(CommandRow).where(
                    CommandRow.robot_id == robot_id,
                    CommandRow.idempotency_key == request.idempotency_key,
                )
            ).first()
            target = request.target.model_dump() if request.target else None
            if previous:
                if (
                    previous.operator_id,
                    previous.kind,
                    previous.target,
                    previous.ttl_ms,
                ) != (operator, request.command, target, request.ttl_ms):
                    raise Conflict(
                        "IDEMPOTENCY_CONFLICT",
                        "Key already belongs to a different request",
                    )
                return self.command_view(previous)
            if request.command == "STOP":
                for pending in session.scalars(
                    select(CommandRow)
                    .where(
                        CommandRow.robot_id == robot_id,
                        CommandRow.state.in_(ACTIVE),
                        CommandRow.kind != "STOP",
                    )
                    .with_for_update()
                ):
                    self._transition(
                        session, pending, "CANCELLED", "STOP_PREEMPTED", operator
                    )
            assert lease.lease_id is not None
            row = CommandRow(
                command_id=str(uuid4()),
                robot_id=robot_id,
                operator_id=operator,
                lease_id=lease.lease_id,
                idempotency_key=request.idempotency_key,
                kind=request.command,
                target=target,
                ttl_ms=request.ttl_ms,
                issued_at=now,
                expires_at=now + timedelta(milliseconds=request.ttl_ms),
                state="QUEUED",
                attempts=0,
            )
            session.add(row)
            session.flush()
            self._audit(
                session,
                robot_id,
                operator,
                "COMMAND_TRANSITION",
                {"from": None, "to": "QUEUED"},
                row.command_id,
            )
            return self.command_view(row)

    def _check_presence(
        self,
        session: Session,
        lease: LeaseRow,
        operators: Callable[[], dict[str, str]] | None,
    ) -> None:
        if (
            operators
            and lease.holder
            and operators().get(lease.holder) != lease.presence_id
        ):
            self._audit(
                session, lease.robot_id, lease.holder, "OPERATOR_DISCONNECTED", {}
            )
            lease.expires_at = datetime.now(UTC)
            lease.holder = lease.lease_id = None

    def dispatch(
        self, robot_id: str, operators: Callable[[], dict[str, str]] | None = None
    ) -> tuple[list[Command], datetime | None, str | None]:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            lease = self._lease(session, robot_id)
            self._check_presence(session, lease, operators)
            now = datetime.now(UTC)
            lease_end = (
                utc(lease.expires_at) if lease.holder and lease.expires_at else None
            )
            commands = []
            rows = list(
                session.scalars(
                    select(CommandRow)
                    .where(
                        CommandRow.robot_id == robot_id, CommandRow.state.in_(ACTIVE)
                    )
                    .order_by(CommandRow.issued_at)
                    .with_for_update()
                )
            )
            # STOP is first even when a previously sent motion is awaiting acknowledgement.
            rows.sort(key=lambda row: row.kind != "STOP")
            for row in rows:
                if utc(row.expires_at) <= now:
                    self._transition(session, row, "EXPIRED", "TTL_ELAPSED")
                    continue
                if not lease_end or lease_end <= now or row.lease_id != lease.lease_id:
                    self._transition(session, row, "CANCELLED", "LEASE_EXPIRED")
                    continue
                if row.state in {"ACKED", "EXECUTING"}:
                    continue
                if (
                    row.last_sent_at
                    and (now - utc(row.last_sent_at)).total_seconds() < 0.5
                ):
                    continue
                self._transition(session, row, "SENT")
                row.attempts += 1
                row.last_sent_at = now
                self._audit(
                    session,
                    robot_id,
                    "gateway",
                    "DELIVERY_ATTEMPT",
                    {"attempt": row.attempts},
                    row.command_id,
                )
                commands.append(
                    Command(
                        command_id=UUID(row.command_id),
                        command=cast(CommandKind, row.kind),
                        target=Point.model_validate(row.target) if row.target else None,
                        idempotency_key=row.idempotency_key,
                        issued_at=utc(row.issued_at),
                        expires_at=utc(row.expires_at),
                        lease_id=UUID(row.lease_id),
                        lease_expires_at=lease_end,
                    )
                )
            return commands, lease_end, lease.lease_id

    def _robot_result(
        self, session: Session, row: CommandRow, status: str, reason: str | None
    ) -> None:
        self._audit(
            session,
            row.robot_id,
            row.robot_id,
            "ROBOT_RESULT",
            {
                "status": status,
                "reason": reason,
                "gateway_state": row.state,
            },
            row.command_id,
        )
        if row.robot_status is None:
            row.robot_status = status

    def feedback(
        self,
        robot_id: str,
        command_id: UUID,
        state: str,
        reason: str | None = None,
        robot_status: str | None = None,
    ) -> None:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            self._lease(session, robot_id)
            row = session.get(CommandRow, str(command_id), with_for_update=True)
            if row is None or row.robot_id != robot_id:
                raise Conflict(
                    "UNKNOWN_COMMAND", "Command does not belong to this robot"
                )
            if row.state == "QUEUED":
                raise Conflict("COMMAND_NOT_SENT", "Command has not been dispatched")
            if state in TERMINAL:
                self._robot_result(
                    session,
                    row,
                    robot_status
                    or {
                        "SUCCEEDED": "completed",
                        "FAILED": "failed",
                        "EXPIRED": "expired",
                        "CANCELLED": "cancelled",
                    }[state],
                    reason,
                )
            if state == "EXECUTING" and row.state == "SENT":
                self._transition(session, row, "ACKED", actor=robot_id)
            if state == "ACKED" and row.state == "EXECUTING":
                return
            self._transition(session, row, state, reason, robot_id)

    def reconcile(self, robot_id: str, snapshot: dict) -> None:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            self._lease(session, robot_id)
            executing = snapshot.get("executing_command_id")
            outcomes = snapshot.get("outcomes", {})
            if not isinstance(outcomes, dict):
                raise Conflict("INVALID_SNAPSHOT", "Outcomes must be an object")
            for row in session.scalars(
                select(CommandRow)
                .where(
                    CommandRow.robot_id == robot_id,
                    or_(
                        CommandRow.state.in_(ACTIVE),
                        CommandRow.command_id.in_(list(outcomes)),
                    ),
                )
                .with_for_update()
            ):
                outcome = outcomes.get(row.command_id)
                if isinstance(outcome, str) and outcome in OUTCOMES:
                    self._robot_result(session, row, outcome, "SNAPSHOT_OUTCOME")
                if row.state in TERMINAL:
                    continue
                if isinstance(outcome, str) and outcome in OUTCOMES:
                    self._transition(
                        session, row, OUTCOMES[outcome], "SNAPSHOT_OUTCOME", robot_id
                    )
                elif utc(row.expires_at) <= datetime.now(UTC):
                    self._transition(session, row, "EXPIRED", "RECONNECT_TTL_ELAPSED")
                elif row.command_id == executing:
                    self._transition(
                        session, row, "EXECUTING", "SNAPSHOT_EXECUTING", robot_id
                    )
                elif row.state == "EXECUTING" or row.reason == "RECONNECT_PENDING":
                    self._transition(
                        session, row, "CANCELLED", "ROBOT_ABANDONED", robot_id
                    )
                else:
                    self._transition(session, row, "QUEUED", "RECONNECT_REQUEUE")
            self._audit(
                session,
                robot_id,
                robot_id,
                "STATE_RECONCILED",
                {
                    "mode": snapshot.get("mode"),
                    "executing_command_id": executing,
                },
            )

    def disconnected(self, robot_id: str) -> None:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            self._lease(session, robot_id)
            for row in session.scalars(
                select(CommandRow)
                .where(CommandRow.robot_id == robot_id, CommandRow.state == "EXECUTING")
                .with_for_update()
            ):
                self._transition(session, row, "ACKED", "RECONNECT_PENDING")

    def sweep(self, operators: Callable[[], dict[str, str]] | None = None) -> None:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            robot_ids = set(
                session.scalars(
                    select(CommandRow.robot_id).where(CommandRow.state.in_(ACTIVE))
                )
            )
            robot_ids.update(
                session.scalars(
                    select(LeaseRow.robot_id).where(LeaseRow.holder.is_not(None))
                )
            )
            for robot_id in sorted(robot_ids):
                lease = self._lease(session, robot_id)
                now = datetime.now(UTC)
                self._check_presence(session, lease, operators)
                for row in session.scalars(
                    select(CommandRow)
                    .where(
                        CommandRow.robot_id == robot_id, CommandRow.state.in_(ACTIVE)
                    )
                    .with_for_update()
                ):
                    if utc(row.expires_at) <= now:
                        self._transition(session, row, "EXPIRED", "TTL_ELAPSED")
                    elif not lease.holder or lease.lease_id != row.lease_id:
                        self._transition(session, row, "CANCELLED", "LEASE_EXPIRED")

    def get(self, robot_id: str, command_id: UUID) -> dict | None:
        self.ensure()
        with self.lock, Session(self.engine) as session:
            row = session.get(CommandRow, str(command_id))
            return self.command_view(row) if row and row.robot_id == robot_id else None

    def audit(self, robot_id: str, after: int = 0) -> list[dict]:
        self.ensure()
        with self.lock, Session(self.engine) as session:
            rows = session.scalars(
                select(AuditRow)
                .where(AuditRow.robot_id == robot_id, AuditRow.audit_id > after)
                .order_by(AuditRow.audit_id)
                .limit(500)
            )
            return [
                {
                    "audit_id": row.audit_id,
                    "robot_id": row.robot_id,
                    "command_id": row.command_id,
                    "actor": row.actor,
                    "action": row.action,
                    "at": utc(row.at),
                    "details": row.details,
                }
                for row in rows
            ]


store = CommandStore()
