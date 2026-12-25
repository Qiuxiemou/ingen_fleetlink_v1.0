import argparse
import asyncio
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import httpx
import yaml  # type: ignore[import-untyped]
from websockets.asyncio.client import connect

from app.models.protocol import Point
from scripts import impairment
from simulator.resilience import ResilientRobot
from simulator.run import Scenario


async def presence_ping(socket) -> None:
    while True:
        await asyncio.sleep(2)
        await socket.send("ping")
        await socket.recv()


async def wait_for(client: httpx.AsyncClient, path: str, predicate, seconds: float = 8):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            response = await client.get(path)
        except httpx.TransportError:
            await asyncio.sleep(0.05)
            continue
        if response.status_code == 200 and predicate(response.json()):
            return response.json()
        await asyncio.sleep(0.05)
    raise AssertionError(f"Timed out waiting for {path}")


async def submit(
    client: httpx.AsyncClient,
    robot_id: str,
    command: str = "STOP",
    ttl_ms: int = 5000,
    key: str | None = None,
) -> dict:
    body: dict = {
        "command": command,
        "idempotency_key": key or str(uuid4()),
        "ttl_ms": ttl_ms,
    }
    if command == "MOVE_TO":
        body["target"] = {"x": 1000, "y": 0}
    response = await client.post(f"/v1/robots/{robot_id}/commands", json=body)
    response.raise_for_status()
    return response.json()


async def scenario(
    profile: dict, token: str, operator_token: str, state_path: str
) -> dict:
    await asyncio.to_thread(impairment.apply, profile)
    robot = ResilientRobot(
        "ws://127.0.0.1:18800/v1/link",
        token,
        Scenario(
            seed=17,
            robot_count=1,
            duration_seconds=100,
            telemetry_hz=5,
            speed_mps=1,
            command_safety=True,
            state_directory=state_path,
            robot_prefix=f"w4-{profile['name']}",
            waypoints=[Point(x=0, y=0), Point(x=5, y=0)],
        ),
        0,
    )
    task = asyncio.create_task(robot.run())
    headers = {"Authorization": f"Bearer {operator_token}"}
    submitted = []
    resume_checked = False
    snapshots = []
    try:
        async with connect(
            "ws://127.0.0.1:18801/v1/operators/presence", additional_headers=headers
        ) as operator:
            await operator.recv()
            heartbeat = asyncio.create_task(presence_ping(operator))
            try:
                async with httpx.AsyncClient(
                    base_url="http://127.0.0.1:18801", headers=headers, timeout=5
                ) as client:
                    await wait_for(
                        client,
                        f"/v1/robots/{robot.robot_id}",
                        lambda value: value["link_state"] == "connected",
                        12,
                    )
                    lease = await client.post(
                        f"/v1/robots/{robot.robot_id}/lease", json={"ttl_seconds": 60}
                    )
                    lease.raise_for_status()
                    await asyncio.sleep(1.2)
                    for index in range(18):
                        submitted.append(
                            await submit(
                                client,
                                robot.robot_id,
                                ttl_ms=(10, 100, 1000)[index % 3],
                            )
                        )
                        await asyncio.sleep(0.04)
                    key = str(uuid4())
                    first = await submit(client, robot.robot_id, key=key)
                    duplicate = await submit(client, robot.robot_id, key=key)
                    assert first["command_id"] == duplicate["command_id"]
                    submitted.append(first)
                    await asyncio.sleep(2)
                    outage = profile.get("blackout_seconds", 0)
                    if outage:
                        move = await submit(client, robot.robot_id, "MOVE_TO", 60000)
                        submitted.append(move)
                        await wait_for(
                            client,
                            f"/v1/robots/{robot.robot_id}/commands/{move['command_id']}",
                            lambda value: value["state"] == "EXECUTING",
                        )
                        original_session = (
                            await client.get(f"/v1/robots/{robot.robot_id}")
                        ).json()["session_id"]
                        await asyncio.to_thread(impairment.blackout, True)
                        await asyncio.sleep(outage)
                        assert robot.robot.mode == "SAFE_HOLD"
                        await asyncio.to_thread(impairment.blackout, False)
                        resumed = await wait_for(
                            client,
                            f"/v1/robots/{robot.robot_id}",
                            lambda value: value["link"]["resumptions"] > 0,
                            10,
                        )
                        assert resumed["session_id"] == original_session
                        await wait_for(
                            client,
                            f"/v1/robots/{robot.robot_id}/commands/{move['command_id']}",
                            lambda value: value["state"] == "CANCELLED",
                        )
                        assert resumed["executing_command_id"] is None
                        resume_checked = True
                    await asyncio.to_thread(impairment.clear)
                    for row in submitted:
                        completed = await wait_for(
                            client,
                            f"/v1/robots/{robot.robot_id}/commands/{row['command_id']}",
                            lambda value: value["state"]
                            in {"SUCCEEDED", "FAILED", "EXPIRED", "CANCELLED"},
                            8,
                        )
                        snapshots.append(completed)
                    audit = (
                        await client.get(f"/v1/robots/{robot.robot_id}/audit")
                    ).json()
                    assert any(item["action"] == "COMMAND_TRANSITION" for item in audit)
                    records = robot.safety.journal.records() if robot.safety else []
                    violations = [
                        row
                        for row in records
                        if row["started_at"]
                        and datetime.fromisoformat(row["started_at"])
                        >= datetime.fromisoformat(row["expires_at"])
                    ]
                    assert not violations
                    assert all(row["execution_count"] <= 1 for row in records)
                    assert any(row["state"] == "EXPIRED" for row in snapshots)
                    return {
                        "profile": profile,
                        "commands": snapshots,
                        "robot_journal": records,
                        "expired_execution_count": len(violations),
                        "duplicate_execution_count": sum(
                            max(0, row["execution_count"] - 1) for row in records
                        ),
                        "expired_commands": sum(
                            row["state"] == "EXPIRED" for row in snapshots
                        ),
                        "expired_at_robot": sum(
                            row["status"] == "expired" for row in records
                        ),
                        "deadman_lag_ms": robot.deadman_lag_ms,
                        "resumption_reconciled": resume_checked,
                        "audit_events": len(audit),
                    }
            finally:
                heartbeat.cancel()
                await asyncio.gather(heartbeat, return_exceptions=True)
    finally:
        robot.ended.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.to_thread(impairment.clear)


async def focused(token: str, operator_token: str, state_path: str) -> dict:
    """Verify real STOP preemption, lease lapse, and a location-free Fari stream."""
    headers = {"Authorization": f"Bearer {operator_token}"}
    robot = ResilientRobot(
        "ws://127.0.0.1:18801/v1/link",
        token,
        Scenario(
            seed=17,
            robot_count=1,
            duration_seconds=40,
            telemetry_hz=5,
            speed_mps=1,
            command_safety=True,
            state_directory=state_path,
            robot_prefix="focused",
            waypoints=[Point(x=0, y=0), Point(x=5, y=0)],
        ),
        0,
    )
    task = asyncio.create_task(robot.run())
    try:
        async with connect(
            "ws://127.0.0.1:18801/v1/operators/presence", additional_headers=headers
        ) as operator:
            await operator.recv()
            ping = asyncio.create_task(presence_ping(operator))
            try:
                async with httpx.AsyncClient(
                    base_url="http://127.0.0.1:18801", headers=headers, timeout=5
                ) as client:
                    await wait_for(
                        client,
                        f"/v1/robots/{robot.robot_id}",
                        lambda value: value["link_state"] == "connected",
                    )
                    (
                        await client.post(
                            f"/v1/robots/{robot.robot_id}/lease",
                            json={"ttl_seconds": 15},
                        )
                    ).raise_for_status()
                    await asyncio.sleep(1.2)
                    move = await submit(client, robot.robot_id, "MOVE_TO", 15000)
                    await wait_for(
                        client,
                        f"/v1/robots/{robot.robot_id}/commands/{move['command_id']}",
                        lambda value: value["state"] == "EXECUTING",
                    )
                    stop = await submit(client, robot.robot_id)
                    await wait_for(
                        client,
                        f"/v1/robots/{robot.robot_id}/commands/{stop['command_id']}",
                        lambda value: value["state"] == "SUCCEEDED",
                    )
                    await wait_for(
                        client,
                        f"/v1/robots/{robot.robot_id}/commands/{move['command_id']}",
                        lambda value: value["state"] == "CANCELLED",
                    )
                    assert robot.robot.mode == "STOPPED"
                    (
                        await client.post(
                            f"/v1/robots/{robot.robot_id}/lease",
                            json={"ttl_seconds": 2},
                        )
                    ).raise_for_status()
                    second = await submit(client, robot.robot_id, "MOVE_TO", 15000)
                    await wait_for(
                        client,
                        f"/v1/robots/{robot.robot_id}/commands/{second['command_id']}",
                        lambda value: value["state"] == "EXECUTING",
                    )
                    await asyncio.sleep(2.3)
                    assert (
                        robot.robot.mode == "SAFE_HOLD" and robot.robot.command is None
                    )
                    result = {"stop_preemption": True, "lease_expiry_safe_hold": True}
                    (
                        await client.post(
                            f"/v1/robots/{robot.robot_id}/lease",
                            json={"ttl_seconds": 15},
                        )
                    ).raise_for_status()
                    third = await submit(client, robot.robot_id, "MOVE_TO", 15000)
                    await wait_for(
                        client,
                        f"/v1/robots/{robot.robot_id}/commands/{third['command_id']}",
                        lambda value: value["state"] == "EXECUTING",
                    )
            finally:
                ping.cancel()
                await asyncio.gather(ping, return_exceptions=True)
        await asyncio.sleep(0.6)
        assert robot.robot.mode == "SAFE_HOLD"
        result["operator_disconnect_safe_hold"] = True
        operator_cli = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "scripts.operator_client",
            robot.robot_id,
            "STOP",
            "--url",
            "http://127.0.0.1:18801",
            env={**os.environ, "OPERATOR_TOKEN": operator_token},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        output, error = await asyncio.wait_for(operator_cli.communicate(), timeout=10)
        assert operator_cli.returncode == 0, error.decode()
        assert json.loads(output.decode().splitlines()[-1])["state"] == "SUCCEEDED"
        result["operator_cli"] = True
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    fari = ResilientRobot(
        "ws://127.0.0.1:18801/v1/link",
        token,
        Scenario(
            seed=17,
            robot_count=1,
            duration_seconds=4,
            telemetry_hz=0,
            speed_mps=1,
            platform="fari",
            robot_prefix="fari",
            command_safety=True,
            state_directory=state_path,
            waypoints=[Point(x=0, y=0), Point(x=1, y=0)],
        ),
        0,
    )
    fari_task = asyncio.create_task(fari.run())
    try:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:18801", timeout=5
        ) as client:
            event = await wait_for(
                client,
                "/v1/robots/fari-0001/events/latest",
                lambda value: value["event_type"] == "STATUS_CHANGED",
            )
            assert set(event) == {"event_type", "mode", "battery"}
            assert (
                await client.get("/v1/robots/fari-0001/telemetry/latest")
            ).status_code == 404
        await fari_task
    finally:
        fari_task.cancel()
        await asyncio.gather(fari_task, return_exceptions=True)
    result["fari_events_without_location"] = True
    return result


async def main_async(args: argparse.Namespace) -> None:
    database_url = os.getenv("FLEETLINK_TEST_DATABASE_URL")
    if not database_url:
        raise ValueError(
            "Set FLEETLINK_TEST_DATABASE_URL to an isolated PostgreSQL database"
        )
    token, operator = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    gateway = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        "18801",
        "--ws-max-size",
        "32768",
        "--log-level",
        "warning",
        "--no-access-log",
        env={
            **os.environ,
            "ROBOT_DEV_TOKEN": token,
            "OPERATOR_TOKENS": json.dumps({"alice": operator}),
            "DATABASE_URL": database_url,
            "LAB_PROBES": "false",
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    profiles = yaml.safe_load(Path("lab/profiles.yaml").read_text())["profiles"]
    if args.profile:
        profiles = [profile for profile in profiles if profile["name"] in args.profile]
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    report: dict = {"profiles": []}
    try:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:18801", timeout=1
        ) as client:
            await wait_for(
                client, "/healthz", lambda value: value["status"] == "ok", 10
            )
        await asyncio.to_thread(impairment.initialize)
        with tempfile.TemporaryDirectory(prefix="fleetlink-w04-") as state:
            if not args.skip_focused:
                report["focused"] = await focused(token, operator, state)
                print("Focused command and Fari checks passed", flush=True)
            for profile in profiles:
                row = await scenario(profile, token, operator, state)
                report["profiles"].append(row)
                output.write_text(json.dumps(report, indent=2), encoding="utf-8")
                print(
                    profile["name"],
                    "expired executions",
                    row["expired_execution_count"],
                    "expired commands",
                    row["expired_commands"],
                    flush=True,
                )
    finally:
        gateway.terminate()
        await gateway.wait()
        await asyncio.to_thread(impairment.clear)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify command safety under the Week 3 network matrix"
    )
    parser.add_argument("--profile", action="append")
    parser.add_argument("--skip-focused", action="store_true")
    parser.add_argument(
        "--output", default="weekly/week-04/results/command_safety.json"
    )
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()
