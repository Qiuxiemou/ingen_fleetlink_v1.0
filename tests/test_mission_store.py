import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.api.control import presence
from app.core.config import settings
from app.db import database
from app.db.fleet import (
    AssignmentRow,
    RobotRow,
    SiteRow,
    TelemetryRollupRow,
    TelemetryRow,
    WaypointRow,
    ZoneRow,
)
from app.main import app
from app.models.fleet import MissionInput, RobotProvision
from app.models.protocol import Pose, Telemetry
from app.services import commands, history, missions
from app.services.commands import CommandStore, Conflict
from app.services.missions import MissionStore
from app.services.retention import run_retention
from app.services.robots import RobotSession, registry


@pytest.fixture
def fleet_db(monkeypatch):
    url = os.getenv("FLEETLINK_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set FLEETLINK_TEST_DATABASE_URL for mission persistence tests")
    schema = "w05_test_" + uuid4().hex
    admin = create_engine(url)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(
        url,
        connect_args={"options": f"-csearch_path={schema}"},
        pool_size=12,
        max_overflow=4,
    )
    store = MissionStore(engine)
    store.ensure()
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(missions, "store", store)
    monkeypatch.setattr(history, "store", store)
    monkeypatch.setattr(commands, "store", CommandStore(engine))
    monkeypatch.setattr(settings, "operator_tokens", {"alice": "mission-test-token"})
    yield store
    registry.robots.clear()
    presence.clear()
    engine.dispose()
    with admin.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    admin.dispose()


def prepare(store, robot_id="mission-robot", platform="rover"):
    store.put(SiteRow, "site", {"name": "Synthetic campus"})
    store.put(ZoneRow, "zone", {"name": "Yard", "site_id": "site"})
    for i in range(2):
        store.put(WaypointRow, f"p{i}", {"zone_id": "zone", "x": float(i), "y": 0.0})
    robot = RobotSession(
        robot_id,
        ["commands-v1", "simulated-motion", "resilience-v1"],
        platform=platform,
    )
    sample = Telemetry(
        pose=Pose(x=0, y=0, theta=0),
        velocity=0,
        battery=95,
        mode="STOPPED",
        mission_step=0,
        sample_seq=1,
    )
    robot.accept_telemetry(sample, datetime.now(UTC))
    store.ingest(robot, sample, datetime.now(UTC))
    store.provision(robot_id, RobotProvision(site_id="site", zone_ids=["zone"]))
    return robot


def new_mission(store, kind="ONESHOT", steps=2):
    return store.create(
        MissionInput(
            name="Patrol",
            site_id="site",
            kind=kind,
            steps=[{"waypoint_id": f"p{i % 2}"} for i in range(steps)],
        )
    )


def finish_command(store, robot_id, status="completed"):
    deliveries, _, _ = commands.store.dispatch(robot_id)
    assert len(deliveries) == 1
    command = deliveries[0]
    commands.store.feedback(robot_id, command.command_id, "EXECUTING")
    commands.store.feedback(
        robot_id,
        command.command_id,
        "SUCCEEDED" if status == "completed" else "FAILED",
        robot_status=status,
    )
    return command


def test_mission_only_advances_on_robot_result_and_deduplicates(fleet_db):
    store = fleet_db
    robot = prepare(store)
    mission = new_mission(store)
    store.assign(mission["mission_id"], robot.robot_id, mission["version"], "alice")
    store.tick()
    assert store.get_mission(mission["mission_id"])["current_step"] == 0
    command = finish_command(store, robot.robot_id)
    assert store.get_mission(mission["mission_id"])["current_step"] == 1
    commands.store.feedback(
        robot.robot_id, command.command_id, "SUCCEEDED", robot_status="completed"
    )
    assert store.get_mission(mission["mission_id"])["current_step"] == 1
    store.tick()
    finish_command(store, robot.robot_id)
    assert store.get_mission(mission["mission_id"])["status"] == "SUCCEEDED"


def test_patrol_loops_only_on_completed_result(fleet_db):
    robot = prepare(fleet_db)
    mission = new_mission(fleet_db, "PATROL", 1)
    fleet_db.assign(mission["mission_id"], robot.robot_id, 1, "alice")
    fleet_db.tick()
    finish_command(fleet_db, robot.robot_id)
    row = fleet_db.get_mission(mission["mission_id"])
    assert (
        row["completed_cycles"] == 1
        and row["current_step"] == 0
        and row["status"] == "RUNNING"
    )


@pytest.mark.parametrize(
    "failure", ["OFFLINE", "BATTERY", "CAPABILITY", "ZONE", "SITE"]
)
def test_assignment_eligibility(fleet_db, failure):
    robot = prepare(fleet_db)
    mission = new_mission(fleet_db)
    with Session(fleet_db.engine) as session, session.begin():
        row = session.get(RobotRow, robot.robot_id)
        if failure == "OFFLINE":
            row.link_state = "OFFLINE"
        elif failure == "BATTERY":
            row.battery = 1
        elif failure == "CAPABILITY":
            row.capabilities = ["stop-only"]
        elif failure == "SITE":
            row.site_id = None
        else:
            session.execute(text("DELETE FROM robot_zone_grants"))
    with pytest.raises(Conflict):
        fleet_db.assign(mission["mission_id"], robot.robot_id, 1, "alice")


def test_pause_waits_for_result_then_resume_and_cancel(fleet_db):
    robot = prepare(fleet_db)
    mission = new_mission(fleet_db)
    fleet_db.assign(mission["mission_id"], robot.robot_id, 1, "alice")
    fleet_db.tick()
    deliveries, _, _ = commands.store.dispatch(robot.robot_id)
    command = deliveries[0]
    row = fleet_db.get_mission(mission["mission_id"])
    paused = fleet_db.action(mission["mission_id"], "pause", row["version"], "alice")
    with pytest.raises(Conflict, match="Wait for the robot result"):
        fleet_db.action(mission["mission_id"], "resume", paused["version"], "alice")
    commands.store.feedback(
        robot.robot_id, command.command_id, "CANCELLED", robot_status="cancelled"
    )
    resumed = fleet_db.action(
        mission["mission_id"], "resume", paused["version"], "alice"
    )
    assert resumed["status"] == "RUNNING" and resumed["current_step"] == 0
    cancelled = fleet_db.action(
        mission["mission_id"], "cancel", resumed["version"], "alice"
    )
    assert cancelled["status"] == "CANCELLED"


def test_manual_edit_optimistic_lock(fleet_db):
    prepare(fleet_db)
    mission = new_mission(fleet_db)
    stores = [MissionStore(fleet_db.engine) for _ in range(8)]
    for store in stores:
        store.ensure()

    def edit(i):
        try:
            stores[i].edit(mission["mission_id"], 1, f"Edited {i}", 25)
            return True
        except Conflict:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(edit, range(8))) == 1


def test_200_assignment_races_with_eight_independent_stores(fleet_db):
    robot = prepare(fleet_db)
    stores = [MissionStore(fleet_db.engine) for _ in range(8)]
    for store in stores:
        store.ensure()

    def assign(i, mission):
        try:
            stores[i].assign(mission["mission_id"], robot.robot_id, 1, f"operator-{i}")
            return True
        except Conflict:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        for _ in range(200):
            mission = new_mission(fleet_db)
            with Session(fleet_db.engine) as session, session.begin():
                session.get(RobotRow, robot.robot_id).last_seen = datetime.now(UTC)
            attempts = [pool.submit(assign, i, mission) for i in range(8)]
            assert sum(future.result() for future in attempts) == 1
            current = fleet_db.get_mission(mission["mission_id"])
            fleet_db.action(
                mission["mission_id"], "cancel", current["version"], "alice"
            )
    with Session(fleet_db.engine) as session:
        assert session.scalar(select(func.count()).select_from(AssignmentRow)) == 200


def test_skip_locked_queue_competing_workers(fleet_db):
    robots = [prepare(fleet_db, f"queue-{i}") for i in range(8)]
    for _ in range(16):
        mission = new_mission(fleet_db)
        fleet_db.action(mission["mission_id"], "queue", 1, "alice")
    stores = [MissionStore(fleet_db.engine) for _ in range(8)]
    for store in stores:
        store.ensure()
    with Session(fleet_db.engine) as session, session.begin():
        for robot in robots:
            session.get(RobotRow, robot.robot_id).last_seen = datetime.now(UTC)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(lambda store: store.auto_assign("queue-worker"), stores)
        )
    assignments = [row for rows in results for row in rows]
    assert len(assignments) == 8
    assert len({row["robot_id"] for row in assignments}) == 8
    assert len({row["mission_id"] for row in assignments}) == 8


def test_history_cursor_binding_ties_and_new_rows(fleet_db):
    prepare(fleet_db)
    for _ in range(5):
        new_mission(fleet_db)
    page = history.listing("missions", {"site_id": "site"}, 2)
    assert len(page["items"]) == 2 and page["next_cursor"]
    with pytest.raises(Conflict):
        history.listing("missions", {"site_id": "other"}, 2, page["next_cursor"])
    with pytest.raises(Conflict):
        history.listing(
            "missions", {"site_id": "site"}, 2, page["next_cursor"] + "tamper"
        )
    seen = {row["mission_id"] for row in page["items"]}
    while page["next_cursor"]:
        page = history.listing("missions", {"site_id": "site"}, 2, page["next_cursor"])
        for row in page["items"]:
            assert row["mission_id"] not in seen
            seen.add(row["mission_id"])
    assert len(seen) == 5


def sample(row_id, robot_id, captured_at, x=1):
    return TelemetryRow(
        sample_id=row_id,
        robot_id=robot_id,
        session_id="retention",
        sample_seq=None,
        captured_at=captured_at,
        received_at=captured_at,
        x=x,
        y=0,
        theta=0,
        velocity=1,
        battery=80,
        mode="PATROL",
        replayed=False,
    )


def test_retention_dry_run_idempotence_platform_policy_and_rollups(fleet_db):
    prepare(fleet_db, "rover")
    prepare(fleet_db, "fari", "fari")
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    with Session(fleet_db.engine) as session, session.begin():
        session.add_all(
            [
                sample(str(uuid4()), "rover", now - timedelta(days=8), 2),
                sample(str(uuid4()), "rover", now - timedelta(days=8, seconds=-10), 4),
                sample(str(uuid4()), "fari", now - timedelta(days=2)),
                sample(str(uuid4()), "fari", now - timedelta(days=9)),
            ]
        )
    before = None
    with Session(fleet_db.engine) as session:
        before = session.scalar(select(func.count()).select_from(TelemetryRow))
    run_retention(True, now)
    assert (
        history.telemetry("rover", now - timedelta(days=9), now, "raw", 50, None)[
            "items"
        ]
        == []
    )
    assert (
        history.telemetry("fari", now - timedelta(days=3), now, "raw", 50, None)[
            "items"
        ]
        == []
    )
    with Session(fleet_db.engine) as session:
        assert session.scalar(select(func.count()).select_from(TelemetryRow)) == before
        assert session.scalar(select(func.count()).select_from(TelemetryRollupRow)) == 0
    run_retention(False, now)
    with Session(fleet_db.engine) as session:
        assert session.scalar(select(func.count()).select_from(TelemetryRow)) == 2
        assert session.scalar(select(func.sum(TelemetryRollupRow.sample_count))) == 3
    run_retention(False, now)
    with Session(fleet_db.engine) as session:
        assert session.scalar(select(func.sum(TelemetryRollupRow.sample_count))) == 3
    rows = history.telemetry("rover", now - timedelta(days=9), now, "1m", 50, None)[
        "items"
    ]
    old = [r for r in rows if r["captured_at"] < now - timedelta(days=7)]
    assert len(old) == 1 and old[0]["sample_count"] == 2 and old[0]["x"] == 3


def test_api_auth_filter_validation_and_mission_flow(fleet_db):
    robot = prepare(fleet_db)
    with TestClient(app) as client:
        assert client.get("/v1/missions").status_code == 401
        client.headers["Authorization"] = "Bearer mission-test-token"
        assert client.get("/v1/sites").json()["items"][0]["site_id"] == "site"
        response = client.post(
            "/v1/missions",
            json={
                "name": "API mission",
                "site_id": "site",
                "steps": [{"waypoint_id": "p0"}],
            },
        )
        assert response.status_code == 201
        mission = response.json()
        response = client.post(
            f"/v1/missions/{mission['mission_id']}/assign",
            json={"version": 1, "robot_id": robot.robot_id},
        )
        assert response.status_code == 201
        page = client.get(
            "/v1/missions",
            params={"site_id": "site", "robot_id": robot.robot_id, "status": "RUNNING"},
        ).json()
        assert len(page["items"]) == 1 and page["next_cursor"] is None
        assert (
            client.get(
                f"/v1/history/robots/{robot.robot_id}/telemetry",
                params={"start": "2026-01-02T00:00:00Z", "end": "2026-01-01T00:00:00Z"},
            ).status_code
            == 422
        )

        assert (
            client.get(
                f"/v1/history/robots/{robot.robot_id}/telemetry",
                params={
                    "start": "2026-01-01T00:00:01Z",
                    "end": "2026-01-02T00:00:00Z",
                    "resolution": "1m",
                },
            ).status_code
            == 422
        )


def test_reconnect_outcome_advances_once(fleet_db):
    robot = prepare(fleet_db)
    mission = new_mission(fleet_db)
    fleet_db.assign(mission["mission_id"], robot.robot_id, 1, "alice")
    fleet_db.tick()
    commands_sent, _, _ = commands.store.dispatch(robot.robot_id)
    snapshot = {
        "mode": "STOPPED",
        "executing_command_id": None,
        "outcomes": {str(commands_sent[0].command_id): "completed"},
    }
    commands.store.reconcile(robot.robot_id, snapshot)
    commands.store.reconcile(robot.robot_id, snapshot)
    assert fleet_db.get_mission(mission["mission_id"])["current_step"] == 1


def test_different_missions_cannot_share_one_robot(fleet_db):
    robot = prepare(fleet_db)
    jobs = [new_mission(fleet_db) for _ in range(8)]
    stores = [MissionStore(fleet_db.engine) for _ in range(8)]
    for store in stores:
        store.ensure()

    def assign(i):
        try:
            stores[i].assign(jobs[i]["mission_id"], robot.robot_id, 1, "alice")
            return True
        except Conflict:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(assign, range(8))) == 1


def test_migration_adopts_legacy_without_losing_commands(fleet_db):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    from app.models.protocol import SubmitCommand

    robot = prepare(fleet_db)
    commands.store.lease(robot.robot_id, "alice", 15)
    original = commands.store.submit(
        robot.robot_id,
        "alice",
        SubmitCommand(command="STOP", idempotency_key="legacy-preservation"),
    )
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with fleet_db.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "001")
        connection.execute(text("DROP TABLE alembic_version"))
    fleet_db.initialized = None
    fleet_db.ensure()
    restored = fleet_db.get(robot.robot_id, UUID(original["command_id"]))
    assert restored["state"] == original["state"]
    with Session(fleet_db.engine) as session:
        assert session.get(RobotRow, robot.robot_id) is not None
        assert session.scalar(text("SELECT version_num FROM alembic_version")) == "004"


def test_duplicate_and_expired_replay_cannot_resurrect_location(fleet_db):
    robot = prepare(fleet_db, "private-fari", "fari")
    payload = robot.telemetry
    fleet_db.ingest(robot, payload, datetime.now(UTC))
    old = payload.model_copy(update={"sample_seq": 2, "replayed": True})
    fleet_db.ingest(robot, old, datetime.now(UTC) - timedelta(days=2))
    with Session(fleet_db.engine) as session:
        assert session.scalar(select(func.count()).select_from(TelemetryRow)) == 1


def test_ten_second_bucket_cursor_and_weighted_values(fleet_db):
    prepare(fleet_db)
    at = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=2)
    with Session(fleet_db.engine) as session, session.begin():
        session.add_all(
            [
                sample(str(uuid4()), "mission-robot", at + timedelta(seconds=1), 2),
                sample(str(uuid4()), "mission-robot", at + timedelta(seconds=5), 4),
                sample(str(uuid4()), "mission-robot", at + timedelta(seconds=11), 8),
            ]
        )
    page = history.telemetry(
        "mission-robot", at, at + timedelta(minutes=1), "10s", 1, None
    )
    assert page["items"][0]["x"] == 3 and page["items"][0]["sample_count"] == 2
    next_page = history.telemetry(
        "mission-robot", at, at + timedelta(minutes=1), "10s", 1, page["next_cursor"]
    )
    assert next_page["items"][0]["x"] == 8 and next_page["next_cursor"] is None


def test_cancel_racing_assignment_cannot_leave_running_robot(fleet_db):
    import threading

    from sqlalchemy import event

    robot = prepare(fleet_db)
    mission = new_mission(fleet_db)
    action_store = MissionStore(fleet_db.engine)
    action_store.ensure()
    ready, proceed = threading.Event(), threading.Event()

    def pause_before_mission_lock(
        connection, cursor, statement, parameters, context, executemany
    ):
        if (
            threading.current_thread().name.startswith("cancel-race")
            and "FROM missions" in statement
            and "FOR UPDATE" in statement
        ):
            ready.set()
            assert proceed.wait(10)

    event.listen(fleet_db.engine, "before_cursor_execute", pause_before_mission_lock)
    try:
        with ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="cancel-race"
        ) as pool:
            future = pool.submit(
                action_store.action, mission["mission_id"], "cancel", 2, "alice"
            )
            assert ready.wait(10)
            fleet_db.assign(mission["mission_id"], robot.robot_id, 1, "alice")
            proceed.set()
            with pytest.raises(Conflict, match="Assignment changed"):
                future.result()
        assert fleet_db.get_mission(mission["mission_id"])["status"] == "RUNNING"
    finally:
        proceed.set()
        event.remove(
            fleet_db.engine, "before_cursor_execute", pause_before_mission_lock
        )


def test_hot_rule_duration_reset_cooldown_and_ack(fleet_db):
    from app.services import alerts

    robot = prepare(fleet_db)
    client = TestClient(app, headers={"Authorization": "Bearer mission-test-token"})
    assert TestClient(app).get("/v1/rules").status_code == 401
    url = "/v1/rules/power"
    assert client.put(
        url,
        json={
            "kind": "LOW_BATTERY",
            "site_id": "site",
            "duration_seconds": 2,
            "cooldown_seconds": 10,
        },
    ).is_success
    assert "runtime" not in client.get("/v1/rules").json()["items"][0]
    start = datetime.now(UTC) - timedelta(minutes=2)

    def check(second, battery):
        with Session(fleet_db.engine) as db, db.begin():
            alerts.evaluate(
                db,
                {robot.robot_id: {"battery": battery, "state": "ONLINE"}},
                start + timedelta(seconds=second),
            )
        return client.get("/v1/events?event_type=ALERT").json()["items"]

    assert not check(0, 5)
    assert not check(1, 90)
    assert not check(2, 5)
    assert not check(3, 5)
    assert len(check(4, 5)) == 1
    check(5, 90)
    check(6, 4)
    assert len(check(9, 4)) == 1
    assert len(check(14, 4)) == 2
    assert len(check(30, 4)) == 2
    page = client.get("/v1/events?limit=1").json()
    second = client.get(
        "/v1/events", params={"limit": 1, "cursor": page["next_cursor"]}
    ).json()
    assert second["items"][0]["event_id"] != page["items"][0]["event_id"]
    event_id = page["items"][0]["event_id"]
    ack = client.post(f"/v1/events/{event_id}/acknowledge").json()
    assert ack["acknowledged_by"] == "alice" and ack["acknowledged_at"]
    assert alerts.acknowledge(event_id, "bob") == ack
    assert client.delete(url).is_success
    assert not client.get("/v1/rules").json()["items"]


def test_mission_and_event_alerts(fleet_db):
    from app.db.fleet import EventRow
    from app.services import alerts

    bot = prepare(fleet_db)
    m = new_mission(fleet_db)
    fleet_db.assign(m["mission_id"], bot.robot_id, 1, "alice")
    kinds = {
        "LINK_DEGRADED",
        "MISSION_OFFLINE",
        "STEP_STALLED",
        "COMMAND_EXPIRED",
        "INTERACTION_STARTED",
    }
    for k in kinds:
        alerts.save(k, alerts.Policy(kind=k, expected_seconds=4, cooldown_seconds=0))
    alerts.save("other", alerts.Policy(kind="LINK_DEGRADED", site_id="elsewhere"))
    now = datetime.now(UTC)
    with Session(fleet_db.engine) as db, db.begin():
        for k in ("COMMAND_EXPIRED", "INTERACTION_STARTED"):
            db.add(
                EventRow(
                    event_id=str(uuid4()),
                    robot_id=bot.robot_id,
                    captured_at=now,
                    event_type=k,
                    payload={},
                )
            )
    for i, state in enumerate(["DEGRADED", "OFFLINE", "OFFLINE"]):
        with Session(fleet_db.engine) as db, db.begin():
            alerts.evaluate(
                db, {bot.robot_id: {"state": state}}, now + timedelta(seconds=i * 5)
            )
    events = history.listing("events", {"event_type": "ALERT"})["items"]
    assert len(events) == len(kinds)
    assert {e["payload"]["kind"] for e in events} == kinds


def test_console_auth_and_bounded_delivery(fleet_db, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    monkeypatch.setattr(settings, "fleet_store_enabled", True)
    for rid in ("one", "two"):
        robot = prepare(fleet_db, rid)
        registry.robots[rid] = robot
    with TestClient(app) as client:
        with client.websocket_connect("/v1/console") as ws:
            ws.send_json({"token": "wrong"})
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        with client.websocket_connect("/v1/console") as ws:
            ws.send_json(
                {"token": "mission-test-token", "robot_ids": ["one"], "site_id": "site"}
            )
            first = ws.receive_json()
            assert [r["robot_id"] for r in first["robots"]] == ["one"]
            ws.send_json({"ack": first["sequence"], "subscribe": {"site_id": "other"}})
            next_frame = ws.receive_json()
            assert all(
                not next_frame[k] for k in ("robots", "missions", "events", "commands")
            )
            ws.send_json({"ack": 0})
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
