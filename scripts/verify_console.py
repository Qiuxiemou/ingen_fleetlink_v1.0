"""Start an isolated gateway, three simulated robots and Vite for Playwright."""

import argparse
import asyncio
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.models.protocol import Point
from scripts.verify_commands import wait_for
from simulator.resilience import ResilientRobot
from simulator.run import Scenario


async def pipe(reader, writer, profile):
    # Bound delayed chunks independently in both directions.
    loop = asyncio.get_running_loop()
    chunks = asyncio.Queue(maxsize=64)

    async def send():
        while True:
            due, chunk = await chunks.get()
            await asyncio.sleep(max(0, due - loop.time()))
            writer.write(chunk)
            await writer.drain()

    sender = asyncio.create_task(send())
    try:
        while chunk := await reader.read(16384):
            mode = profile.read_text().strip()
            if mode == "blackout":
                while profile.read_text().strip() == "blackout":
                    await asyncio.sleep(0.03)
                return
            delay = 0.45 if mode == "delay" else 0.0
            if mode.startswith("ms="):
                delay = float(mode[3:]) / 1000
            await chunks.put((loop.time() + delay, chunk))
    finally:
        sender.cancel()
        await asyncio.gather(sender, return_exceptions=True)


async def run(record, folder, url, risk_demo=False):
    profile = folder / "profile"
    profile.write_text("clean")
    token, operator = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    env = {
        **os.environ,
        "DATABASE_URL": url,
        "OPERATOR_TOKENS": json.dumps({"reviewer": operator}),
        "ROBOT_DEV_TOKEN": token,
        "FLEET_STORE_ENABLED": "true",
        "LAB_PROBES": "false",
        "FLEET_API": "http://127.0.0.1:18806",
        "W06_TOKEN": operator,
        "W06_PROFILE": str(profile),
        "W06_RECORD": str(int(record)),
    }

    if risk_demo:
        env["LINK_PREDICTOR_ENABLED"] = "true"

    async def proxy(reader, writer):
        upstream, out = await asyncio.open_connection("127.0.0.1", 18806)
        tasks = [
            asyncio.create_task(pipe(reader, out, profile)),
            asyncio.create_task(pipe(upstream, writer, profile)),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            writer.close()
            out.close()

    relay = await asyncio.start_server(proxy, "127.0.0.1", 18807)
    services = []
    bots = []
    tasks = []
    try:
        for cmd in [
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--port",
                "18806",
                "--no-access-log",
            ],
            [
                "node",
                "console/node_modules/vite/bin/vite.js",
                "console",
                "--port",
                "15173",
                "--strictPort",
            ],
        ]:
            services.append(
                await asyncio.create_subprocess_exec(
                    *cmd, env=env, stdout=asyncio.subprocess.DEVNULL
                )
            )
        async with httpx.AsyncClient(
            base_url=env["FLEET_API"],
            headers={"Authorization": "Bearer " + operator},
            timeout=12,
        ) as http:
            await wait_for(http, "/healthz", lambda x: x["status"] == "ok", 15)

            async def request(path, body, method="PUT"):
                res = await http.request(method, "/v1/" + path, json=body)
                res.raise_for_status()
                return res.json()

            await request("sites/Harbor", {"name": "Harbor"})
            await request("zones/yard", {"site_id": "Harbor", "name": "Yard"})
            route = [(2, 2), (13, 2), (13, 8), (2, 8)]
            for i, (x, y) in enumerate(route):
                await request(f"waypoints/wp{i}", {"zone_id": "yard", "x": x, "y": y})
            scenario = Scenario(
                seed=22,
                robot_count=3,
                robot_prefix="Rover",
                duration_seconds=180,
                telemetry_hz=5,
                speed_mps=1,
                command_safety=True,
                waypoints=[Point(x=x, y=y) for x, y in route],
            )
            for i, (x, y) in enumerate([(4, 5), (10, 6), (2, 2)]):
                bot = ResilientRobot(
                    f"ws://127.0.0.1:{18806 if i else 18807}/v1/link",
                    token,
                    scenario,
                    i,
                )
                bot.robot.x, bot.robot.y = x, y
                bots.append(bot)
                tasks.append(asyncio.create_task(bot.run()))
                await wait_for(
                    http,
                    f"/v1/robots/{bot.robot_id}/telemetry/latest",
                    lambda v: "telemetry" in v,
                    12,
                )
                await request(
                    "fleet/robots/" + bot.robot_id,
                    {"site_id": "Harbor", "zone_ids": ["yard"]},
                )
            m = await request(
                "missions",
                {
                    "site_id": "Harbor",
                    "name": "Harbor perimeter",
                    "kind": "PATROL",
                    "steps": [{"waypoint_id": f"wp{i}"} for i in [1, 2, 3, 0]],
                },
                "POST",
            )
            await request(
                "missions/" + m["mission_id"] + "/assign",
                {"version": m["version"], "robot_id": bots[-1].robot_id},
                "POST",
            )
            for kind in [
                "COMMAND_EXPIRED",
                "LINK_DEGRADED",
                "MISSION_OFFLINE",
                "STEP_STALLED",
                "LOW_BATTERY",
            ]:
                await request(
                    "rules/" + kind,
                    {
                        "kind": kind,
                        "site_id": "Harbor",
                        "duration_seconds": 2 if kind == "LINK_DEGRADED" else 0,
                        "severity": (
                            "critical" if kind == "COMMAND_EXPIRED" else "warning"
                        ),
                    },
                )
            test = await asyncio.create_subprocess_exec(
                "node",
                *(
                    ["record-risk.cjs"]
                    if risk_demo
                    else ["node_modules/@playwright/test/cli.js", "test"]
                ),
                cwd="console",
                env=env,
            )
            if await test.wait():
                raise SystemExit(1)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        relay.close()
        await relay.wait_closed()
        for service in services:
            if service.returncode is None:
                service.terminate()
            await service.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--risk-demo", action="store_true")
    args = parser.parse_args()
    base = make_url(os.environ["FLEETLINK_TEST_DATABASE_URL"])
    engine = create_engine(base)
    schema = "console_test_" + uuid4().hex
    with engine.begin() as db:
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        url = base.update_query_dict(
            {"options": "-csearch_path=" + schema}
        ).render_as_string(hide_password=False)
        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(run(args.record, Path(folder), url, args.risk_demo))
    finally:
        with engine.begin() as db:
            db.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


if __name__ == "__main__":
    main()
