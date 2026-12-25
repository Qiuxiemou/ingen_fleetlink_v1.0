import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.api.console import observations
from app.core.config import settings
from app.main import app
from app.models.protocol import Pose, Telemetry
from app.services import ingestion, missions
from app.services.link_predictor import FEATURES, at_risk, load_model
from app.services.robots import RobotSession, registry
from experiments.harness import trial, windows


def sample(n):
    return Telemetry(
        sample_seq=n,
        buffer_depth=2,
        pose=Pose(x=0, y=0, theta=0),
        mode="STOPPED",
        velocity=0,
        battery=88,
        mission_step=0,
    )


def test_window_cut_and_censoring():
    rows = list(windows([(t, [1.0]) for t in (1, 2, 3, 12, 13)], [12], 22))
    assert [r[-2:] for r in rows] == [[0, ""], [1, 10], [1, 9], [0, ""]]


def test_paired_replay():
    config = json.loads(Path("experiments/matrix.json").read_text())
    clean = trial(config, ("clean", 0, 0), 1, 0)
    assert clean == trial(config, ("clean", 0, 0), 1, 0)
    assert clean[0][5] == 1 and clean[0][11] == 0
    assert trial(config, ("delay", 300, 0), 1, 0)[0][12] == 1
    outage = trial(config, ("sudden", 0, 0), 1, 0)
    assert outage[0][9] == 1 and any(w[-2] for w in outage[1])


def test_integrity_of_committed_matrix():
    import csv
    import gzip
    from collections import Counter

    with gzip.open("weekly/week-07/results/trials.csv.gz", "rt") as source:
        rows = list(csv.DictReader(source))
    counts = Counter((r["profile"], r["fleet"]) for r in rows)
    assert len(counts) == 45 and set(counts.values()) == {100}
    assert len({r["trial"] for r in rows}) == 4500
    assert sum(int(r["violations"]) for r in rows) == 0


def test_score_and_advisory_flag(monkeypatch):
    bot = RobotSession("rover", [])
    bot.accept_telemetry(sample(1), datetime.now(UTC))
    monkeypatch.setattr(registry, "robots", {"rover": bot})
    bot.quality.observe_rtt(10)
    assert load_model()["features"] == FEATURES
    assert not at_risk([3, 0, 0, 0, 0.1, 0.9, 0.5, 1])
    monkeypatch.setattr(settings, "link_predictor_enabled", False)
    assert "link_at_risk" not in observations()["rover"]
    monkeypatch.setattr(settings, "link_predictor_enabled", True)
    assert isinstance(observations()["rover"]["link_at_risk"], bool)
    bot.connected = False
    assert "link_at_risk" not in observations()["rover"]


def test_metrics_and_correlation(monkeypatch):
    cid = str(uuid4())
    monkeypatch.setattr(
        registry, "robots", {"secret-label": RobotSession("secret-label", [])}
    )
    with TestClient(app) as client:
        resp = client.get("/metrics", headers={"X-Request-ID": cid})
        assert resp.headers["X-Request-ID"] == cid
        assert 'fleetlink_robots{state="ONLINE"} 1.0' in resp.text
        assert "secret-label" not in resp.text
        for name in (
            "messages",
            "command_outcomes",
            "heartbeat_rtt_seconds",
            "fanout_seconds",
            "db_seconds",
            "assignment_conflicts",
        ):
            assert "fleetlink_" + name in resp.text
        assert (
            client.get("/healthz", headers={"X-Request-ID": "invalid"}).headers[
                "X-Request-ID"
            ]
            != "invalid"
        )


def test_commit_failure_never_acknowledges(monkeypatch):
    def fail(rows):
        raise SQLAlchemyError("injected failure")

    monkeypatch.setattr(ingestion, "write", fail)
    monkeypatch.setattr(settings, "batch_ingest", True)
    monkeypatch.setattr(settings, "fleet_store_enabled", True)
    monkeypatch.setattr(settings, "robot_dev_token", "unit")
    monkeypatch.setattr(registry, "robots", {})
    # Keep the publisher independent of the failing storage fixture.
    monkeypatch.setattr("app.api.console.snapshot", lambda *args: {})
    frame = {
        "protocol_version": 1,
        "msg_type": "HELLO",
        "seq": 1,
        "robot_id": "unit",
        "session_id": None,
        "sent_at": datetime.now(UTC).isoformat(),
        "payload": {"token": "unit", "capabilities": ["buffer-depth-v1"]},
    }
    with TestClient(app) as client, client.websocket_connect("/v1/link") as socket:
        socket.send_json(frame)
        welcome = socket.receive_json()
        assert welcome["payload"]["report_depth"]
        socket.send_json(
            {
                **frame,
                "msg_type": "TELEMETRY",
                "seq": 2,
                "session_id": welcome["session_id"],
                "payload": sample(1).model_dump(mode="json"),
            }
        )
        assert socket.receive_json()["msg_type"] == "SAFETY"
        assert registry.robots["unit"].last_sample_seq == 0


def test_pg_group_commit_dedup_retention(monkeypatch):
    url = os.getenv("FLEETLINK_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    engine = create_engine(url)
    store = missions.MissionStore(engine)
    monkeypatch.setattr(missions, "store", store)
    robots = [RobotSession(str(uuid4()), ["resilience-v1"]) for _ in range(5)]

    async def scenario():
        writer = ingestion.Writer()
        worker = asyncio.create_task(writer.run())
        now = datetime.now(UTC)
        try:
            for n, stamp in ((1, now), (1, now), (2, now - timedelta(days=5000))):
                await asyncio.gather(
                    *(writer.persist(r, sample(n), stamp) for r in robots)
                )
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    try:
        asyncio.run(scenario())
        with engine.connect() as db:
            for r in robots:
                assert (
                    db.scalar(
                        text(
                            "SELECT count(*) FROM telemetry_samples WHERE robot_id=:rid"
                        ),
                        {"rid": r.robot_id},
                    )
                    == 1
                )
    finally:
        engine.dispose()


def test_malformed_batch_member_is_isolated(monkeypatch):
    def reject(rows):
        if any(robot["robot_id"] == "bad" for robot, _ in rows):
            raise ValueError("malformed row")

    monkeypatch.setattr(ingestion, "write", reject)

    async def exercise():
        writer = ingestion.Writer()
        receipts = [asyncio.get_running_loop().create_future() for _ in range(3)]
        await writer.flush(
            [
                ({"robot_id": rid}, None, f)
                for rid, f in zip(["a", "bad", "b"], receipts, strict=True)
            ]
        )
        assert receipts[0].result() is None and receipts[2].result() is None
        assert isinstance(receipts[1].exception(), SQLAlchemyError)

    asyncio.run(exercise())


def test_heartbeat_passes_pending_write_without_advancing_resume(monkeypatch):
    from app.gateway.link import Link
    from app.models.protocol import Envelope

    async def exercise():
        robot = RobotSession("r", ["commands-v1"])
        frames = asyncio.Queue()
        link = Link(None)
        monkeypatch.setattr(link, "receive", frames.get)
        heartbeat = asyncio.Event()
        unblock = asyncio.Event()
        started = asyncio.Event()
        sent = []

        async def send(kind, payload):
            sent.append(kind.value)
            if kind.value == "HEARTBEAT_ACK":
                heartbeat.set()

        async def wait_db(*args):
            started.set()
            await unblock.wait()

        monkeypatch.setattr(link, "send", send)
        monkeypatch.setattr(link, "persist", wait_db)
        monkeypatch.setattr(settings, "fleet_store_enabled", True)
        link.reader = asyncio.create_task(link.read_ahead(robot))
        try:

            def message(kind, seq, payload):
                return Envelope(
                    protocol_version=1,
                    robot_id="r",
                    session_id=robot.session_id,
                    seq=seq,
                    msg_type=kind,
                    sent_at=datetime.now(UTC),
                    payload=payload,
                )

            await frames.put(message("TELEMETRY", 1, sample(1).model_dump()))
            commit = asyncio.create_task(link.process(robot))
            await asyncio.wait_for(started.wait(), 1)
            await frames.put(message("HEARTBEAT", 2, {}))
            await asyncio.wait_for(heartbeat.wait(), 1)
            assert robot.last_sample_seq == 0 and sent == ["HEARTBEAT_ACK"]
            unblock.set()
            await commit
            assert robot.last_sample_seq == 1 and sent[-1] == "TELEMETRY_ACK"
        finally:
            link.reader.cancel()
            await asyncio.gather(link.reader, return_exceptions=True)

    asyncio.run(exercise())
