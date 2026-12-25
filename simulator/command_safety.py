import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from app.models.protocol import Command, CommandAck, CommandResult, ResultStatus
from simulator.run import Robot


class CommandJournal:
    def __init__(self, path: Path | None = None):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(path) if path else ":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("""
            CREATE TABLE IF NOT EXISTS commands (
                command_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL,
                command TEXT NOT NULL, status TEXT NOT NULL, reason TEXT,
                started_at TEXT, expires_at TEXT, execution_count INTEGER NOT NULL DEFAULT 0
            )
        """)
        # A restarted process has abandoned its in-flight physical state.
        self.connection.execute(
            "UPDATE commands SET status='cancelled', reason='PROCESS_RESTART' "
            "WHERE status='executing'"
        )
        self.connection.commit()

    def find(self, command: Command) -> sqlite3.Row | None:
        return self.connection.execute(
            "SELECT * FROM commands WHERE command_id=? OR idempotency_key=?",
            (str(command.command_id), command.idempotency_key),
        ).fetchone()

    def remember(
        self,
        command: Command,
        status: str,
        reason: str | None,
        started: datetime | None = None,
    ) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT INTO commands VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(command.command_id),
                    command.idempotency_key,
                    command.model_dump_json(exclude={"lease_expires_at"}),
                    status,
                    reason,
                    started.isoformat() if started else None,
                    command.expires_at.isoformat() if command.expires_at else None,
                    int(started is not None),
                ),
            )

    def finish(self, result: CommandResult) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE commands SET status=?, reason=? WHERE command_id=?",
                (result.status, result.reason, str(result.command_id)),
            )

    def started(self, command_id: UUID, at: datetime) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE commands SET started_at=?, execution_count=1 WHERE command_id=? AND execution_count=0",
                (at.isoformat(), str(command_id)),
            )

    def outcomes(self) -> dict[str, str]:
        rows = self.connection.execute(
            "SELECT command_id,status FROM commands WHERE status != 'executing' ORDER BY rowid DESC LIMIT 64"
        )
        return {row["command_id"]: row["status"] for row in rows}

    def records(self) -> list[dict]:
        return [
            dict(row)
            for row in self.connection.execute("SELECT * FROM commands ORDER BY rowid")
        ]

    def close(self) -> None:
        self.connection.close()


class CommandSafety:
    def __init__(
        self,
        robot: Robot,
        journal: CommandJournal,
        *,
        monotonic: Callable[[], float] = time.perf_counter,
        wall: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.monotonic = monotonic
        self.wall = wall
        self.robot = robot
        self.journal = journal
        self.offset = 0.0
        self.uncertainty = float("inf")
        self.command_deadline = 0.0
        self.lease_deadline = 0.0
        self.robot.mode = "SAFE_HOLD"

    def observe_clock(
        self, server_time: datetime, sent_wall: datetime, sent_clock: float
    ) -> None:
        elapsed = max(0, self.monotonic() - sent_clock)
        midpoint = sent_wall + timedelta(seconds=elapsed / 2)
        self.offset = (server_time - midpoint).total_seconds()
        self.uncertainty = elapsed / 2 + 0.005
        if self.robot.command and self.robot.command.expires_at and self.clock_safe():
            remaining = (
                self.robot.command.expires_at - self.server_now()
            ).total_seconds() - self.uncertainty
            self.command_deadline = min(
                self.command_deadline, self.monotonic() + remaining
            )

    def server_now(self) -> datetime:
        return self.wall() + timedelta(seconds=self.offset)

    def clock_safe(self) -> bool:
        return self.uncertainty <= 0.1 and abs(self.offset) <= 2

    def _reject(
        self, command: Command, status: ResultStatus, reason: str
    ) -> tuple[list[CommandAck], list[CommandResult]]:
        cancelled = (
            self.hold(f"PROTECTIVE_{reason}") if command.command == "STOP" else []
        )
        result = CommandResult(
            command_id=command.command_id, status=status, reason=reason
        )
        self.journal.remember(command, status, reason)
        return [], cancelled + [result]

    def accept(self, command: Command) -> tuple[list[CommandAck], list[CommandResult]]:
        cached = self.journal.find(command)
        if cached:
            previous = Command.model_validate_json(cached["command"])
            immutable = {"lease_expires_at"}
            if previous.model_dump(exclude=immutable) != command.model_dump(
                exclude=immutable
            ):
                return [], [
                    CommandResult(
                        command_id=command.command_id,
                        status="rejected",
                        reason="IDEMPOTENCY_CONFLICT",
                    )
                ]
            if cached["status"] == "executing":
                return [
                    CommandAck(command_id=command.command_id, state="EXECUTING")
                ], []
            return [], [
                CommandResult(
                    command_id=command.command_id,
                    status=cached["status"],
                    reason=cached["reason"],
                )
            ]
        if (
            not command.idempotency_key
            or not command.expires_at
            or not command.issued_at
        ):
            # Missing immutable identity is a protocol error, and cannot create a journal key.
            return [], [
                CommandResult(
                    command_id=command.command_id,
                    status="rejected",
                    reason="MISSING_SAFETY_FIELDS",
                )
            ]
        if command.expires_at <= self.server_now():
            return self._reject(command, "expired", "ARRIVED_AFTER_EXPIRY")
        if not self.clock_safe():
            return self._reject(command, "rejected", "CLOCK_UNCERTAIN")
        now = self.server_now() + timedelta(seconds=self.uncertainty)
        if command.expires_at <= now:
            return self._reject(command, "expired", "ARRIVED_AFTER_EXPIRY")
        if command.command != "STOP" and (
            not command.lease_id
            or not command.lease_expires_at
            or command.lease_expires_at <= now
        ):
            return self._reject(command, "rejected", "LEASE_EXPIRED")
        self.journal.remember(command, "executing", None)
        # Recheck after the durable reservation, so filesystem latency cannot admit a stale command.
        now = self.server_now() + timedelta(seconds=self.uncertainty)
        if command.expires_at <= now or (
            command.command != "STOP"
            and command.lease_expires_at
            and command.lease_expires_at <= now
        ):
            result = CommandResult(
                command_id=command.command_id,
                status="expired",
                reason="EXPIRED_DURING_ADMISSION",
            )
            self.journal.finish(result)
            cancelled = (
                self.hold("PROTECTIVE_ADMISSION_EXPIRY")
                if command.command == "STOP"
                else []
            )
            return [], cancelled + [result]
        self.command_deadline = self.monotonic() + max(
            0, (command.expires_at - now).total_seconds()
        )
        self.lease_deadline = (
            self.monotonic() + max(0, (command.lease_expires_at - now).total_seconds())
            if command.lease_expires_at
            else self.command_deadline
        )
        action_time = self.server_now()
        results = self.robot.apply(command)
        self.journal.started(command.command_id, action_time)
        for result in results:
            self.journal.finish(result)
        return [
            CommandAck(command_id=command.command_id, state="ACKED"),
            CommandAck(command_id=command.command_id, state="EXECUTING"),
        ], results

    def renew_lease(self, lease_id: UUID | None, expires_at: datetime | None) -> None:
        command = self.robot.command
        if (
            command
            and lease_id == command.lease_id
            and expires_at
            and self.clock_safe()
        ):
            now = self.server_now() + timedelta(seconds=self.uncertainty)
            self.lease_deadline = self.monotonic() + max(
                0, (expires_at - now).total_seconds()
            )

    def hold(self, reason: str, expired: bool = False) -> list[CommandResult]:
        results = []
        if self.robot.command:
            result = CommandResult(
                command_id=self.robot.command.command_id,
                status="expired" if expired else "cancelled",
                reason=reason,
            )
            self.journal.finish(result)
            results.append(result)
        self.robot.command = None
        self.robot.mode = "SAFE_HOLD"
        return results

    def advance(self, dt: float):
        if self.robot.command:
            remaining = self.command_deadline - self.monotonic()
            if remaining <= 0:
                results = self.hold("EXECUTION_TTL_ELAPSED", expired=True)
                telemetry, _ = self.robot.advance(0)
                return telemetry, results
            if self.lease_deadline <= self.monotonic() or not self.clock_safe():
                results = self.hold("LEASE_OR_CLOCK_UNSAFE")
                telemetry, _ = self.robot.advance(0)
                return telemetry, results
            dt = min(dt, remaining, max(0, self.lease_deadline - self.monotonic()))
        telemetry, result = self.robot.advance(dt)
        if result:
            self.journal.finish(result)
        return telemetry, [result] if result else []

    def snapshot(self, include_pose: bool = True) -> dict:
        snapshot: dict[str, object] = {
            "mode": self.robot.mode,
            "executing_command_id": (
                str(self.robot.command.command_id) if self.robot.command else None
            ),
            "outcomes": self.journal.outcomes(),
        }
        if include_pose:
            snapshot["pose"] = {
                "x": self.robot.x,
                "y": self.robot.y,
                "theta": self.robot.theta,
            }
        return snapshot
