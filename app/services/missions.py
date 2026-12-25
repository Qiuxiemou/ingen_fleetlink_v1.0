"""Transactional mission operations and durable ingestion (PostgreSQL deployment)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.commands import AuditRow, CommandRow, LeaseRow
from app.db.fleet import (
    AssignmentRow,
    EventRow,
    MissionRow,
    MissionStepRow,
    RetentionPolicyRow,
    RobotRow,
    SiteRow,
    TelemetryRow,
    WaypointRow,
    ZoneGrantRow,
    ZoneRow,
)
from app.models.fleet import MissionInput, RobotProvision
from app.models.protocol import RobotEvent, Telemetry
from app.services.commands import TERMINAL, CommandStore, Conflict, utc
from app.services.robots import RobotSession


def view(row) -> dict:
    return jsonable_encoder(
        {column.name: getattr(row, column.name) for column in row.__table__.columns}
    )


def insert_for(session: Session, model):
    return (
        pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    )(model)


def ensure_robot(session: Session, robot_id: str) -> None:
    session.execute(
        insert_for(session, RobotRow)
        .values(
            robot_id=robot_id,
            platform="rover",
            capabilities=[],
            battery=0,
            link_state="OFFLINE",
        )
        .on_conflict_do_nothing(index_elements=["robot_id"])
    )


def change(mission: MissionRow, status: str, reason: str | None = None) -> None:
    mission.status, mission.reason = status, reason
    mission.version += 1
    mission.updated_at = datetime.now(UTC)


def apply_result(session: Session, command: CommandRow, status: str) -> None:
    """Called in the command-result transaction, including reconnect outcomes."""
    if not command.assignment_id or command.mission_result_applied:
        return
    initial = session.get(AssignmentRow, command.assignment_id)
    if initial is None:
        return
    mission = session.get(MissionRow, initial.mission_id, with_for_update=True)
    assignment = session.get(AssignmentRow, initial.assignment_id, with_for_update=True)
    if (
        not mission
        or not assignment
        or assignment.current_command_id != command.command_id
    ):
        return
    command.mission_result_applied = True
    if assignment.status not in {"ACTIVE", "PAUSED"}:
        return
    if (
        status == "cancelled"
        and assignment.status == "PAUSED"
        and mission.reason == "OPERATOR_PAUSED"
    ):
        assignment.current_command_id = None
        return
    if status == "completed":
        count = len(
            list(
                session.scalars(
                    select(MissionStepRow.step_id).where(
                        MissionStepRow.mission_id == mission.mission_id
                    )
                )
            )
        )
        mission.current_step += 1
        assignment.current_command_id = None
        if mission.current_step >= count:
            if mission.kind == "PATROL":
                mission.current_step = 0
                mission.completed_cycles += 1
                change(mission, mission.status)
            else:
                change(mission, "SUCCEEDED")
                assignment.status, assignment.ended_at = "SUCCEEDED", datetime.now(UTC)
        else:
            change(mission, mission.status)
    else:
        assignment.status, assignment.ended_at = "FAILED", datetime.now(UTC)
        change(mission, "FAILED", "ROBOT_" + status.upper())
    if assignment.status not in {"ACTIVE", "PAUSED"}:
        lease = session.get(LeaseRow, assignment.robot_id)
        if lease and lease.assignment_id == assignment.assignment_id:
            session.add(
                AuditRow(
                    robot_id=assignment.robot_id,
                    actor="mission-worker",
                    action="LEASE_RELEASED",
                    at=datetime.now(UTC),
                    details={"assignment_id": assignment.assignment_id},
                )
            )
            lease.holder = lease.lease_id = lease.assignment_id = None
            lease.expires_at = datetime.now(UTC)
    session.add(
        AuditRow(
            robot_id=assignment.robot_id,
            command_id=command.command_id,
            actor=assignment.robot_id,
            action="MISSION_PROGRESS",
            at=datetime.now(UTC),
            details={
                "mission_id": mission.mission_id,
                "status": mission.status,
                "current_step": mission.current_step,
            },
        )
    )
    session.add(
        EventRow(
            event_id=str(uuid4()),
            robot_id=assignment.robot_id,
            captured_at=datetime.now(UTC),
            event_type="MISSION_RESULT",
            payload={
                "mission_id": mission.mission_id,
                "command_id": command.command_id,
                "status": status,
                "current_step": mission.current_step,
            },
        )
    )


class MissionStore(CommandStore):
    def put(self, model, key: str, values: dict) -> dict:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            pk = next(iter(model.__table__.primary_key.columns)).name
            row = session.get(model, key, with_for_update=True)
            if row is None:
                row = model(**{pk: key}, **values)
                session.add(row)
            else:
                for name, value in values.items():
                    if (
                        isinstance(row, (ZoneRow, WaypointRow))
                        and name != "name"
                        and getattr(row, name) != value
                    ):
                        raise Conflict(
                            "REFERENCE_IMMUTABLE",
                            "Create a new zone or waypoint instead of changing a referenced coordinate or site",
                        )
                    setattr(row, name, value)
            session.flush()
            return view(row)

    def provision(self, robot_id: str, request: RobotProvision) -> dict:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            self._lease(session, robot_id)
            row = session.get(RobotRow, robot_id, with_for_update=True)
            assert row is not None
            if session.get(SiteRow, request.site_id) is None:
                raise Conflict("UNKNOWN_SITE", "Create the site first")
            if session.scalar(
                select(AssignmentRow.assignment_id).where(
                    AssignmentRow.robot_id == robot_id,
                    AssignmentRow.status.in_(["ACTIVE", "PAUSED"]),
                )
            ):
                raise Conflict(
                    "ROBOT_ASSIGNED", "Cancel the active assignment before provisioning"
                )
            for zone_id in request.zone_ids:
                zone = session.get(ZoneRow, zone_id)
                if zone is None or zone.site_id != request.site_id:
                    raise Conflict(
                        "ZONE_SITE_MISMATCH",
                        "Every granted zone must belong to the site",
                    )
            row.site_id = request.site_id
            session.execute(
                delete(ZoneGrantRow).where(ZoneGrantRow.robot_id == robot_id)
            )
            session.add_all(
                [
                    ZoneGrantRow(robot_id=robot_id, zone_id=z)
                    for z in set(request.zone_ids)
                ]
            )
            return view(row)

    def ingest(
        self,
        robot: RobotSession,
        payload: Telemetry | RobotEvent | None = None,
        captured_at: datetime | None = None,
    ) -> None:
        self.ensure()
        now = datetime.now(UTC)
        with self.lock, Session(self.engine) as session, session.begin():
            ensure_robot(session, robot.robot_id)
            row = session.get(RobotRow, robot.robot_id, with_for_update=True)
            assert row is not None
            row.platform, row.capabilities = robot.platform, robot.capabilities
            row.link_state = robot.quality.update(robot.connected)
            row.last_seen = now
            # Replayed history cannot replace the latest battery observation.
            if robot.telemetry is not None:
                row.battery = robot.telemetry.battery
            if isinstance(payload, RobotEvent):
                row.battery = payload.battery
            captured = utc(captured_at or now)
            policy = session.get(RetentionPolicyRow, robot.platform)
            days = policy.raw_days if policy else (1 if robot.platform == "fari" else 7)
            if captured < now - timedelta(days=days) or captured > now + timedelta(
                seconds=2
            ):
                return
            if isinstance(payload, Telemetry):
                data = {
                    "sample_id": str(uuid4()),
                    "robot_id": robot.robot_id,
                    "session_id": str(robot.session_id),
                    "sample_seq": payload.sample_seq,
                    "captured_at": captured,
                    "received_at": now,
                    "x": payload.pose.x,
                    "y": payload.pose.y,
                    "theta": payload.pose.theta,
                    "velocity": payload.velocity,
                    "battery": payload.battery,
                    "mode": payload.mode,
                    "replayed": payload.replayed,
                }
                session.execute(
                    insert_for(session, TelemetryRow)
                    .values(**data)
                    .on_conflict_do_nothing(
                        index_elements=["robot_id", "session_id", "sample_seq"]
                    )
                )
            elif isinstance(payload, RobotEvent):
                session.add(
                    EventRow(
                        event_id=str(uuid4()),
                        robot_id=robot.robot_id,
                        captured_at=captured,
                        event_type=payload.event_type,
                        payload=payload.model_dump(mode="json"),
                    )
                )

    def create(self, request: MissionInput) -> dict:
        self.ensure()
        now = datetime.now(UTC)
        with self.lock, Session(self.engine) as session, session.begin():
            if session.get(SiteRow, request.site_id) is None:
                raise Conflict("UNKNOWN_SITE", "Create the site first")
            for step in request.steps:
                assert step is not None
                waypoint = session.get(WaypointRow, step.waypoint_id)
                assert waypoint is not None
                zone = session.get(ZoneRow, waypoint.zone_id) if waypoint else None
                if not zone or zone.site_id != request.site_id:
                    raise Conflict(
                        "WAYPOINT_SITE_MISMATCH",
                        "All steps must be inside the mission site",
                    )
            mission = MissionRow(
                mission_id=str(uuid4()),
                site_id=request.site_id,
                name=request.name,
                kind=request.kind,
                status="DRAFT",
                required_capabilities=list(
                    set(request.required_capabilities)
                    | {"commands-v1", "simulated-motion"}
                ),
                min_battery=request.min_battery,
                current_step=0,
                completed_cycles=0,
                version=1,
                created_at=now,
                updated_at=now,
            )
            session.add(mission)
            session.flush()
            for index, step in enumerate(request.steps):
                session.add(
                    MissionStepRow(
                        step_id=str(uuid4()),
                        mission_id=mission.mission_id,
                        waypoint_id=step.waypoint_id,
                        step_order=index,
                        ttl_ms=step.ttl_ms,
                    )
                )
            return view(mission)

    def get_mission(self, mission_id: str) -> dict:
        self.ensure()
        with Session(self.engine) as session:
            row = session.get(MissionRow, mission_id)
            if not row:
                raise Conflict("UNKNOWN_MISSION", "Mission does not exist")
            return {
                **view(row),
                "steps": [
                    view(s)
                    for s in session.scalars(
                        select(MissionStepRow)
                        .where(MissionStepRow.mission_id == mission_id)
                        .order_by(MissionStepRow.step_order)
                    )
                ],
            }

    def _eligible(self, session: Session, robot: RobotRow, mission: MissionRow) -> None:
        if robot.site_id != mission.site_id:
            raise Conflict("SITE_MISMATCH", "Robot is not provisioned at this site")
        if (
            robot.link_state == "OFFLINE"
            or not robot.last_seen
            or utc(robot.last_seen) < datetime.now(UTC) - timedelta(seconds=2.5)
        ):
            raise Conflict("ROBOT_OFFLINE", "Fresh online robot state is required")
        if robot.battery < mission.min_battery:
            raise Conflict(
                "LOW_BATTERY", "Robot is below the mission battery threshold"
            )
        if (
            not set(mission.required_capabilities) <= set(robot.capabilities)
            or "stop-only" in robot.capabilities
        ):
            raise Conflict("CAPABILITY_MISMATCH", "Robot cannot execute this mission")
        zones = set(
            session.scalars(
                select(WaypointRow.zone_id)
                .join(
                    MissionStepRow,
                    MissionStepRow.waypoint_id == WaypointRow.waypoint_id,
                )
                .where(MissionStepRow.mission_id == mission.mission_id)
            )
        )
        grants = set(
            session.scalars(
                select(ZoneGrantRow.zone_id).where(
                    ZoneGrantRow.robot_id == robot.robot_id
                )
            )
        )
        if not zones <= grants:
            raise Conflict(
                "ZONE_FORBIDDEN", "Robot does not have every required zone grant"
            )

    def _assign(
        self, session: Session, robot: RobotRow, mission: MissionRow, actor: str
    ) -> dict:
        self._eligible(session, robot, mission)
        if mission.status not in {"DRAFT", "QUEUED"}:
            raise Conflict(
                "MISSION_NOT_AVAILABLE", "Mission is already assigned or terminal"
            )
        if session.scalar(
            select(AssignmentRow.assignment_id).where(
                AssignmentRow.robot_id == robot.robot_id,
                AssignmentRow.status.in_(["ACTIVE", "PAUSED"]),
            )
        ):
            raise Conflict("ROBOT_ASSIGNED", "Robot already owns an assignment")
        row = AssignmentRow(
            assignment_id=str(uuid4()),
            robot_id=robot.robot_id,
            mission_id=mission.mission_id,
            status="ACTIVE",
            actor=actor,
            assigned_at=datetime.now(UTC),
        )
        session.add(row)
        change(mission, "RUNNING")
        self._audit(
            session,
            robot.robot_id,
            actor,
            "MISSION_ASSIGNED",
            {"mission_id": mission.mission_id, "assignment_id": row.assignment_id},
        )
        session.flush()
        return view(row)

    def assign(self, mission_id: str, robot_id: str, version: int, actor: str) -> dict:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            lease = self._lease(session, robot_id)
            robot = session.get(RobotRow, robot_id, with_for_update=True)
            assert robot is not None
            mission = session.get(MissionRow, mission_id, with_for_update=True)
            if not mission:
                raise Conflict("UNKNOWN_MISSION", "Mission does not exist")
            if mission.version != version:
                raise Conflict("VERSION_CONFLICT", "Reload the current mission version")
            if lease.holder:
                raise Conflict(
                    "LEASE_HELD", "Release operator control before assigning a mission"
                )
            return self._assign(session, robot, mission, actor)

    def auto_assign(self, actor: str) -> list[dict]:
        self.ensure()
        assigned = []
        # Each candidate robot is locked before claiming the next compatible queue row.
        with Session(self.engine) as read:
            if not read.scalar(
                select(MissionRow.mission_id)
                .where(MissionRow.status == "QUEUED")
                .limit(1)
            ):
                return []
            robots = list(
                read.scalars(select(RobotRow.robot_id).order_by(RobotRow.robot_id))
            )
        for robot_id in robots:
            with Session(self.engine) as session, session.begin():
                lease = session.scalar(
                    select(LeaseRow)
                    .where(LeaseRow.robot_id == robot_id)
                    .with_for_update(skip_locked=True)
                )
                if lease is None:
                    continue
                lease = self._lease(session, robot_id)
                if lease.holder:
                    continue
                robot = session.scalar(
                    select(RobotRow)
                    .where(RobotRow.robot_id == robot_id)
                    .with_for_update(skip_locked=True)
                )
                if not robot or session.scalar(
                    select(AssignmentRow.assignment_id).where(
                        AssignmentRow.robot_id == robot_id,
                        AssignmentRow.status.in_(["ACTIVE", "PAUSED"]),
                    )
                ):
                    continue
                candidates = list(
                    session.scalars(
                        select(MissionRow.mission_id)
                        .where(
                            MissionRow.status == "QUEUED",
                            MissionRow.site_id == robot.site_id,
                        )
                        .order_by(MissionRow.created_at, MissionRow.mission_id)
                    )
                )
                for mission_id in candidates:
                    mission = session.scalar(
                        select(MissionRow)
                        .where(
                            MissionRow.mission_id == mission_id,
                            MissionRow.status == "QUEUED",
                        )
                        .with_for_update(skip_locked=True)
                    )
                    if mission is None:
                        continue
                    try:
                        self._eligible(session, robot, mission)
                    except Conflict:
                        continue
                    assigned.append(self._assign(session, robot, mission, actor))
                    break
        return assigned

    def edit(
        self, mission_id: str, version: int, name: str, min_battery: float
    ) -> dict:
        self.ensure()
        with Session(self.engine) as session, session.begin():
            # Atomic compare-and-swap rather than a read followed by an unconditional write.
            result = session.execute(
                text(
                    "UPDATE missions SET name=:name, min_battery=:battery, version=version+1, updated_at=:now WHERE mission_id=:id AND version=:version AND status IN ('DRAFT','QUEUED') RETURNING mission_id"
                ),
                {
                    "name": name,
                    "battery": min_battery,
                    "now": datetime.now(UTC),
                    "id": mission_id,
                    "version": version,
                },
            ).first()
            if not result:
                raise Conflict(
                    "VERSION_CONFLICT", "Mission changed or is no longer editable"
                )
            return view(session.get(MissionRow, mission_id))

    def action(self, mission_id: str, action: str, version: int, actor: str) -> dict:
        self.ensure()
        with self.lock, Session(self.engine) as session, session.begin():
            prior = session.scalar(
                select(AssignmentRow).where(
                    AssignmentRow.mission_id == mission_id,
                    AssignmentRow.status.in_(["ACTIVE", "PAUSED"]),
                )
            )
            lease = self._lease(session, prior.robot_id) if prior else None
            if prior:
                session.get(RobotRow, prior.robot_id, with_for_update=True)
            mission = session.get(MissionRow, mission_id, with_for_update=True)
            if not mission or mission.version != version:
                raise Conflict("VERSION_CONFLICT", "Reload the current mission")
            if (
                prior is None
                and session.scalar(
                    select(AssignmentRow.assignment_id).where(
                        AssignmentRow.mission_id == mission_id,
                        AssignmentRow.status.in_(["ACTIVE", "PAUSED"]),
                    )
                )
                is not None
            ):
                raise Conflict(
                    "VERSION_CONFLICT",
                    "Assignment changed while preparing the action; reload the mission",
                )
            assignment = (
                session.get(AssignmentRow, prior.assignment_id, with_for_update=True)
                if prior
                else None
            )
            allowed = {
                "queue": {"DRAFT"},
                "pause": {"RUNNING"},
                "resume": {"PAUSED"},
                "cancel": {"DRAFT", "QUEUED", "RUNNING", "PAUSED"},
            }
            if mission.status not in allowed[action]:
                raise Conflict(
                    "INVALID_MISSION_STATE", "Action is invalid for the current state"
                )
            if action == "resume" and assignment:
                robot = session.get(RobotRow, assignment.robot_id)
                assert robot is not None
                self._eligible(session, robot, mission)
                if assignment.current_command_id:
                    command = session.get(CommandRow, assignment.current_command_id)
                    if command and command.robot_status is None:
                        raise Conflict(
                            "OUTCOME_PENDING",
                            "Wait for the robot result or reconnect reconciliation",
                        )
                    assignment.current_command_id = None
            change(
                mission,
                {
                    "queue": "QUEUED",
                    "pause": "PAUSED",
                    "resume": "RUNNING",
                    "cancel": "CANCELLED",
                }[action],
                "OPERATOR_PAUSED" if action == "pause" else None,
            )
            if assignment:
                assignment.status = {
                    "pause": "PAUSED",
                    "resume": "ACTIVE",
                    "cancel": "CANCELLED",
                }[action]
                if action == "cancel":
                    assignment.ended_at = datetime.now(UTC)
                if action in {"pause", "cancel"}:
                    if assignment.current_command_id:
                        command = session.get(
                            CommandRow,
                            assignment.current_command_id,
                            with_for_update=True,
                        )
                        if command:
                            self._transition(
                                session,
                                command,
                                "CANCELLED",
                                "MISSION_" + action.upper(),
                                actor,
                            )
                    if lease and lease.assignment_id == assignment.assignment_id:
                        self._audit(
                            session,
                            assignment.robot_id,
                            actor,
                            "LEASE_RELEASED",
                            {"assignment_id": assignment.assignment_id},
                        )
                        lease.holder = lease.lease_id = lease.assignment_id = None
                        lease.expires_at = datetime.now(UTC)
                self._audit(
                    session,
                    assignment.robot_id,
                    actor,
                    "MISSION_" + action.upper(),
                    {"mission_id": mission_id},
                )
            return view(mission)

    def tick(self) -> None:
        self.ensure()
        with Session(self.engine) as read:
            candidates = select(AssignmentRow.robot_id).where(
                AssignmentRow.status == "ACTIVE"
            )
            if settings.scheduler_prefilter:
                # Read only candidates due for a step, a terminal check or a lease
                # renewal. The existing transaction below revalidates all three.
                candidates = (
                    candidates.outerjoin(
                        LeaseRow, LeaseRow.robot_id == AssignmentRow.robot_id
                    )
                    .outerjoin(
                        CommandRow,
                        CommandRow.command_id == AssignmentRow.current_command_id,
                    )
                    .where(
                        or_(
                            CommandRow.state.is_(None),
                            CommandRow.state.in_(TERMINAL),
                            LeaseRow.lease_id.is_(None),
                            LeaseRow.assignment_id.is_(None),
                            LeaseRow.assignment_id != AssignmentRow.assignment_id,
                            LeaseRow.expires_at.is_(None),
                            LeaseRow.expires_at
                            < datetime.now(UTC) + timedelta(seconds=2),
                        )
                    )
                )
            robot_ids = list(read.scalars(candidates))
        for robot_id in sorted(robot_ids):
            with self.lock, Session(self.engine) as session, session.begin():
                lease = self._lease(session, robot_id)
                robot = session.get(RobotRow, robot_id, with_for_update=True)
                prior = session.scalar(
                    select(AssignmentRow).where(
                        AssignmentRow.robot_id == robot_id,
                        AssignmentRow.status == "ACTIVE",
                    )
                )
                if not prior:
                    continue
                mission = session.get(
                    MissionRow, prior.mission_id, with_for_update=True
                )
                assignment = session.get(
                    AssignmentRow, prior.assignment_id, with_for_update=True
                )
                assert (
                    assignment is not None and mission is not None and robot is not None
                )
                if assignment.status != "ACTIVE":
                    continue
                try:
                    self._eligible(session, robot, mission)
                except Conflict:
                    # Keep identity for reconnection; no progress or new command is assumed.
                    continue
                if lease.holder and lease.assignment_id != assignment.assignment_id:
                    continue
                if assignment.current_command_id:
                    command = session.get(CommandRow, assignment.current_command_id)
                    if command and command.state in TERMINAL:
                        assignment.status = "PAUSED"
                        change(mission, "PAUSED", "COMMAND_OUTCOME_PENDING")
                        self._audit(
                            session,
                            robot_id,
                            "mission-worker",
                            "MISSION_PAUSED",
                            {
                                "mission_id": mission.mission_id,
                                "reason": "COMMAND_OUTCOME_PENDING",
                            },
                        )
                        if lease.assignment_id == assignment.assignment_id:
                            self._audit(
                                session,
                                robot_id,
                                "mission-worker",
                                "LEASE_RELEASED",
                                {"assignment_id": assignment.assignment_id},
                            )
                            lease.holder = lease.lease_id = lease.assignment_id = None
                        continue
                now = datetime.now(UTC)
                if (
                    lease.assignment_id != assignment.assignment_id
                    or not lease.lease_id
                ):
                    lease.assignment_id, lease.lease_id = assignment.assignment_id, str(
                        uuid4()
                    )
                    lease.holder, lease.acquired_at, lease.presence_id = (
                        "__mission__:" + assignment.assignment_id,
                        now,
                        None,
                    )
                    self._audit(
                        session,
                        robot_id,
                        "mission-worker",
                        "LEASE_ACQUIRED",
                        {"assignment_id": assignment.assignment_id},
                    )
                if not lease.expires_at or utc(lease.expires_at) < now + timedelta(
                    seconds=2
                ):
                    lease.expires_at = now + timedelta(seconds=3)
                    self._audit(
                        session,
                        robot_id,
                        "mission-worker",
                        "LEASE_RENEWED",
                        {
                            "assignment_id": assignment.assignment_id,
                            "expires_at": lease.expires_at.isoformat(),
                        },
                    )
                if assignment.current_command_id:
                    continue
                step = session.scalar(
                    select(MissionStepRow).where(
                        MissionStepRow.mission_id == mission.mission_id,
                        MissionStepRow.step_order == mission.current_step,
                    )
                )
                assert step is not None
                waypoint = session.get(WaypointRow, step.waypoint_id)
                assert waypoint is not None
                command = CommandRow(
                    command_id=str(uuid4()),
                    robot_id=robot_id,
                    assignment_id=assignment.assignment_id,
                    operator_id=lease.holder,
                    lease_id=lease.lease_id,
                    idempotency_key=f"{assignment.assignment_id}:{mission.completed_cycles}:{mission.current_step}:{uuid4()}",
                    kind="MOVE_TO",
                    target={"x": waypoint.x, "y": waypoint.y},
                    ttl_ms=step.ttl_ms,
                    issued_at=now,
                    expires_at=now + timedelta(milliseconds=step.ttl_ms),
                    state="QUEUED",
                    attempts=0,
                )
                session.add(command)
                session.flush()
                assignment.current_command_id = command.command_id
                self._audit(
                    session,
                    robot_id,
                    "mission-worker",
                    "COMMAND_TRANSITION",
                    {"from": None, "to": "QUEUED", "mission_id": mission.mission_id},
                    command.command_id,
                )


store = MissionStore()
