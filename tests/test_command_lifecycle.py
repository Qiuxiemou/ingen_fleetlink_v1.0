import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import StaticPool

from app.api.control import presence
from app.core.config import settings
from app.main import app
from app.models.protocol import Command, Point, SubmitCommand
from app.services import commands
from app.services.commands import CommandStore, Conflict
from app.services.robots import registry
from simulator.command_safety import CommandJournal, CommandSafety
from simulator.run import Robot, Scenario


@pytest.fixture
def command_store():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    instance = CommandStore(engine)
    instance.ensure()
    yield instance
    engine.dispose()


def request(
    kind: str = "MOVE_TO", key: str | None = None, ttl: int = 5000
) -> SubmitCommand:
    return SubmitCommand(
        command=kind,
        idempotency_key=key or str(uuid4()),
        ttl_ms=ttl,
        target=Point(x=2, y=0) if kind == "MOVE_TO" else None,
    )


def safety(path: Path | None = None) -> CommandSafety:
    scenario = Scenario(
        seed=17,
        robot_count=1,
        duration_seconds=5,
        telemetry_hz=5,
        speed_mps=1,
        waypoints=[Point(x=0, y=0), Point(x=1, y=0)],
    )
    result = CommandSafety(Robot.seeded(scenario, 0), CommandJournal(path))
    result.observe_clock(datetime.now(UTC), datetime.now(UTC), time.perf_counter())
    return result


def wire(kind: str = "MOVE_TO", ttl: float = 5) -> Command:
    now = datetime.now(UTC)
    return Command(
        command_id=uuid4(),
        idempotency_key=str(uuid4()),
        command=kind,
        target=Point(x=10, y=0) if kind == "MOVE_TO" else None,
        issued_at=now,
        expires_at=now + timedelta(seconds=ttl),
        lease_id=uuid4(),
        lease_expires_at=now + timedelta(seconds=15),
    )


def test_idempotency_and_persistent_transitions(command_store: CommandStore) -> None:
    command_store.lease("r", "alice", 15)
    submitted = request(key="same-request")
    first = command_store.submit("r", "alice", submitted)
    second = command_store.submit("r", "alice", submitted)
    assert first["command_id"] == second["command_id"]
    with pytest.raises(Conflict, match="different request"):
        command_store.submit("r", "alice", request("STOP", "same-request"))
    outgoing, _, _ = command_store.dispatch("r")
    assert len(outgoing) == 1
    cid = outgoing[0].command_id
    for state in ("ACKED", "EXECUTING", "SUCCEEDED"):
        command_store.feedback("r", cid, state)
    restarted = CommandStore(command_store.engine)
    assert restarted.get("r", cid)["state"] == "SUCCEEDED"
    transitions = [
        row["details"]["to"]
        for row in restarted.audit("r")
        if row["action"] == "COMMAND_TRANSITION"
    ]
    assert transitions == ["QUEUED", "SENT", "ACKED", "EXECUTING", "SUCCEEDED"]


def test_expiry_and_stop_priority(command_store: CommandStore) -> None:
    command_store.lease("r", "alice", 15)
    stale = command_store.submit("r", "alice", request(ttl=10))
    time.sleep(0.03)
    command_store.sweep()
    assert command_store.get("r", UUID(stale["command_id"]))["state"] == "EXPIRED"
    motion = command_store.submit("r", "alice", request())
    stop = command_store.submit("r", "alice", request("STOP"))
    outgoing, _, _ = command_store.dispatch("r")
    assert [str(item.command_id) for item in outgoing] == [stop["command_id"]]
    assert command_store.get("r", UUID(motion["command_id"]))["state"] == "CANCELLED"


def test_robot_rejects_expired_and_deduplicates_across_restart(tmp_path: Path) -> None:
    path = tmp_path / "robot.sqlite3"
    robot = safety(path)
    expired = wire(ttl=-1)
    _, results = robot.accept(expired)
    assert results[0].status == "expired"
    stop = wire("STOP")
    robot.accept(stop)
    robot.accept(stop)
    assert sum(row["execution_count"] for row in robot.journal.records()) == 1
    robot.journal.close()
    restarted = safety(path)
    _, result = restarted.accept(stop)
    assert result[0].status == "completed"
    assert sum(row["execution_count"] for row in restarted.journal.records()) == 1
    restarted.journal.close()


def test_safe_hold_and_execution_deadlines() -> None:
    robot = safety()
    move = wire()
    robot.accept(move)
    robot.lease_deadline = time.perf_counter() - 1
    telemetry, result = robot.advance(0.05)
    assert telemetry.mode == "SAFE_HOLD"
    assert result[0].status == "cancelled"
    robot.accept(wire())
    robot.command_deadline = time.perf_counter() - 1
    telemetry, result = robot.advance(0.05)
    assert telemetry.mode == "SAFE_HOLD" and result[0].status == "expired"
    robot.uncertainty = 0.2
    _, result = robot.accept(wire())
    assert result[0].reason == "CLOCK_UNCERTAIN"
    robot.journal.close()


def test_lease_ownership_audit_immutability_and_old_disconnect(
    command_store: CommandStore,
) -> None:
    command_store.lease("r", "alice", 15, presence_id="old")
    with pytest.raises(Conflict):
        command_store.lease("r", "bob", 15)
    with pytest.raises(Conflict):
        command_store.submit("r", "bob", request())
    command_store.lease("r", "alice", 15, presence_id="new")
    command_store.disconnect_operator("alice", "old")
    command_store.submit("r", "alice", request())
    command_store.disconnect_operator("alice", "new")
    command_store.sweep()
    assert any(
        row["action"] == "OPERATOR_DISCONNECTED" for row in command_store.audit("r")
    )
    for statement in (
        "UPDATE fleetlink_audit SET actor='tampered'",
        "DELETE FROM fleetlink_audit",
    ):
        with pytest.raises(DBAPIError), command_store.engine.begin() as connection:
            connection.execute(text(statement))


def test_reconciliation_clears_abandoned_execution(command_store: CommandStore) -> None:
    command_store.lease("r", "alice", 15)
    row = command_store.submit("r", "alice", request())
    cid = UUID(row["command_id"])
    command_store.dispatch("r")
    command_store.feedback("r", cid, "EXECUTING")
    command_store.disconnected("r")
    assert command_store.get("r", cid)["state"] == "ACKED"
    command_store.reconcile("r", {"mode": "SAFE_HOLD", "executing_command_id": None})
    assert command_store.get("r", cid)["state"] == "CANCELLED"


def test_late_robot_result_is_retained_after_gateway_expiry(
    command_store: CommandStore,
) -> None:
    command_store.lease("r", "alice", 15)
    row = command_store.submit("r", "alice", request("STOP", ttl=10))
    cid = UUID(row["command_id"])
    command_store.dispatch("r")
    time.sleep(0.03)
    command_store.sweep()
    command_store.feedback("r", cid, "SUCCEEDED")
    result = command_store.get("r", cid)
    assert result["state"] == "EXPIRED" and result["robot_status"] == "completed"
    assert any(event["action"] == "ROBOT_RESULT" for event in command_store.audit("r"))


def test_expired_stop_protectively_halts_without_execution() -> None:
    robot = safety()
    robot.accept(wire())
    expired = wire("STOP", ttl=-1)
    _, results = robot.accept(expired)
    assert robot.robot.mode == "SAFE_HOLD" and robot.robot.command is None
    assert any(
        result.command_id == expired.command_id and result.status == "expired"
        for result in results
    )
    record = next(
        row
        for row in robot.journal.records()
        if row["command_id"] == str(expired.command_id)
    )
    assert record["execution_count"] == 0
    robot.journal.close()


def test_operator_presence_api(
    monkeypatch: pytest.MonkeyPatch, command_store: CommandStore
) -> None:
    monkeypatch.setattr(commands, "store", command_store)
    monkeypatch.setattr(
        settings, "operator_tokens", {"alice": "alice-test", "bob": "bob-test"}
    )
    monkeypatch.setattr(registry, "robots", {})
    presence.clear()
    registry.connect("r", ["commands-v1"])
    alice = {"Authorization": "Bearer alice-test"}
    bob = {"Authorization": "Bearer bob-test"}
    with TestClient(app) as client:
        assert (
            client.post("/v1/robots/r/lease", json={"ttl_seconds": 15}).status_code
            == 401
        )
        with client.websocket_connect(
            "/v1/operators/presence", headers=alice
        ) as operator:
            assert operator.receive_json()["operator_id"] == "alice"
            assert (
                client.post("/v1/robots/r/lease", headers=alice, json={}).status_code
                == 200
            )
            response = client.post(
                "/v1/robots/r/commands",
                headers=alice,
                json=request("STOP").model_dump(mode="json"),
            )
            assert response.status_code == 202
            assert (
                client.post(
                    "/v1/robots/r/commands",
                    headers=bob,
                    json=request("STOP").model_dump(mode="json"),
                ).status_code
                == 409
            )
        command_store.sweep()
        with pytest.raises(Conflict):
            command_store.submit("r", "alice", request())


def test_fari_event_has_no_location_fields() -> None:
    robot = safety()
    assert "pose" not in robot.snapshot(include_pose=False)
    robot.journal.close()


def test_disk_delay_cannot_admit_an_expired_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    robot = safety()
    persist = robot.journal.remember

    def slow_reservation(*args, **kwargs):
        persist(*args, **kwargs)
        time.sleep(0.06)

    monkeypatch.setattr(robot.journal, "remember", slow_reservation)
    _, result = robot.accept(wire(ttl=0.04))
    assert result[0].status == "expired"
    assert robot.robot.command is None
    assert sum(row["execution_count"] for row in robot.journal.records()) == 0
    robot.journal.close()


@pytest.mark.parametrize("offset", [-3.0, 3.0])
def test_unsafe_clock_offset_refuses_motion(offset: float) -> None:
    robot = safety()
    robot.offset = offset
    _, result = robot.accept(wire(ttl=30))
    assert result[0].reason == "CLOCK_UNCERTAIN"
    assert robot.robot.command is None
    assert sum(row["execution_count"] for row in robot.journal.records()) == 0
    robot.journal.close()
