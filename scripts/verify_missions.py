import asyncio
import json
import os
import secrets
import sys
from pathlib import Path
from uuid import uuid4

import httpx

from app.models.protocol import Point
from scripts.verify_commands import wait_for
from simulator.resilience import ResilientRobot
from simulator.run import Scenario


async def main():
    database_url = os.environ["FLEETLINK_TEST_DATABASE_URL"]
    token, operator = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    identity = "w05-" + uuid4().hex[:8]
    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "ROBOT_DEV_TOKEN": token,
        "OPERATOR_TOKENS": json.dumps({"reviewer": operator}),
        "FLEET_STORE_ENABLED": "true",
        "LAB_PROBES": "false",
    }

    async def server():
        return await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "18805",
            "--log-level",
            "warning",
            "--no-access-log",
            env=env,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )

    gateway = await server()
    bot_task = None
    robot = None
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:18805",
        headers={"Authorization": "Bearer " + operator},
        timeout=5,
    ) as client:

        async def put(path, data):
            response = await client.put(path, json=data)
            response.raise_for_status()
            return response.json()

        async def post(path, data=None):
            response = await client.post(path, json=data)
            response.raise_for_status()
            return response.json()

        try:
            await wait_for(client, "/healthz", lambda x: x["status"] == "ok", 10)
            scenario = Scenario(
                seed=17,
                robot_count=1,
                robot_prefix=identity,
                duration_seconds=45,
                telemetry_hz=5,
                speed_mps=1.5,
                command_safety=True,
                waypoints=[Point(x=0, y=0), Point(x=0.6, y=0)],
            )
            robot = ResilientRobot("ws://127.0.0.1:18805/v1/link", token, scenario, 0)
            bot_task = asyncio.create_task(robot.run())
            robot_id = identity + "-0001"
            await wait_for(
                client,
                f"/v1/robots/{robot_id}/telemetry/latest",
                lambda x: "telemetry" in x,
                10,
            )
            await put(f"/v1/sites/{identity}", {"name": "Synthetic acceptance site"})
            await put(
                f"/v1/zones/{identity}", {"name": "Permitted zone", "site_id": identity}
            )
            await put(
                f"/v1/waypoints/{identity}-a", {"zone_id": identity, "x": 0, "y": 0}
            )
            await put(
                f"/v1/waypoints/{identity}-b", {"zone_id": identity, "x": 0.6, "y": 0}
            )
            await put(
                f"/v1/fleet/robots/{robot_id}",
                {"site_id": identity, "zone_ids": [identity]},
            )
            mission = await post(
                "/v1/missions",
                {
                    "name": "Actual simulator mission",
                    "site_id": identity,
                    "steps": [
                        {"waypoint_id": identity + "-a"},
                        {"waypoint_id": identity + "-b"},
                    ],
                },
            )
            await post(
                f"/v1/missions/{mission['mission_id']}/queue",
                {"version": mission["version"]},
            )
            completed = await wait_for(
                client,
                f"/v1/missions/{mission['mission_id']}",
                lambda x: x["status"] == "SUCCEEDED",
                20,
            )
            assert completed["current_step"] == 2
            assignments = (
                await client.get(
                    "/v1/assignments", params={"mission_id": mission["mission_id"]}
                )
            ).json()
            assert len(assignments["items"]) == 1
            latest = (
                await client.get(f"/v1/robots/{robot_id}/telemetry/latest")
            ).json()
            from datetime import UTC, datetime, timedelta

            end = datetime.now(UTC) + timedelta(seconds=1)
            history = (
                await client.get(
                    f"/v1/history/robots/{robot_id}/telemetry",
                    params={
                        "start": (end - timedelta(minutes=1)).isoformat(),
                        "end": end.isoformat(),
                        "limit": 200,
                    },
                )
            ).json()
            assert len(history["items"]) >= 2
            command_page = (
                await client.get(f"/v1/history/robots/{robot_id}/commands")
            ).json()
            assert len(command_page["items"]) == 2 and all(
                x["robot_status"] == "completed" for x in command_page["items"]
            )
            gateway.terminate()
            await gateway.wait()
            gateway = await server()
            await wait_for(client, "/healthz", lambda x: x["status"] == "ok", 10)
            restored = (
                await client.get(f"/v1/missions/{mission['mission_id']}")
            ).json()
            assert restored["status"] == "SUCCEEDED" and restored["current_step"] == 2
            durable = (
                await client.get(
                    f"/v1/history/robots/{robot_id}/telemetry",
                    params={
                        "start": (end - timedelta(minutes=1)).isoformat(),
                        "end": end.isoformat(),
                        "limit": 200,
                    },
                )
            ).json()
            assert {x["sample_id"] for x in history["items"]} <= {
                x["sample_id"] for x in durable["items"]
            }
            output = {
                "mission_id": mission["mission_id"],
                "robot_id": robot_id,
                "status": restored["status"],
                "completed_steps": 2,
                "robot_completed_commands": 2,
                "history_samples_before_restart": len(history["items"]),
                "history_survived_restart": True,
                "queue_assignment": True,
                "latest_mode": latest["telemetry"]["mode"],
            }
            target = Path("weekly/week-05/results/mission_acceptance.json")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(output, indent=2), encoding="utf-8")
            print(json.dumps(output, indent=2))
        finally:
            if robot:
                robot.ended.set()
            if bot_task:
                await asyncio.gather(bot_task, return_exceptions=True)
            gateway.terminate()
            await gateway.wait()


if __name__ == "__main__":
    asyncio.run(main())
