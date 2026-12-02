import asyncio
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import httpx
from websockets.asyncio.client import connect

from scripts.verify_commands import presence_ping, wait_for


async def main() -> None:
    database_url = os.environ["FLEETLINK_TEST_DATABASE_URL"]
    token, operator_token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    gateway = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        "18803",
        "--log-level",
        "warning",
        "--no-access-log",
        env={
            **os.environ,
            "DATABASE_URL": database_url,
            "ROBOT_DEV_TOKEN": token,
            "OPERATOR_TOKENS": json.dumps({"java-tester": operator_token}),
            "LAB_PROBES": "false",
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    java = None
    try:
        headers = {"Authorization": f"Bearer {operator_token}"}
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:18803", headers=headers, timeout=5
        ) as client:
            await wait_for(client, "/healthz", lambda value: value["status"] == "ok")
            source = str(Path("clients/java").resolve())
            java = await asyncio.create_subprocess_exec(
                "docker",
                "run",
                "--rm",
                "--name",
                "fleetlink-w04-java-check",
                "--add-host",
                "host.docker.internal:host-gateway",
                "-v",
                f"{source}:/client",
                "-w",
                "/client",
                "-e",
                "ROBOT_DEV_TOKEN",
                "-e",
                "GATEWAY_URL=ws://host.docker.internal:18803/v1/link",
                "-e",
                "DURATION_SECONDS=8",
                "-e",
                "JAVA_STATE_FILE=/tmp/java-state.json",
                "maven:3.9-eclipse-temurin-17",
                "java",
                "-cp",
                "target/classes:target/dependency/*",
                "FleetLinkClient",
                env={**os.environ, "ROBOT_DEV_TOKEN": token},
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await wait_for(
                client,
                "/v1/robots/java-reference",
                lambda value: value["link_state"] == "connected",
                15,
            )
            async with connect(
                "ws://127.0.0.1:18803/v1/operators/presence", additional_headers=headers
            ) as socket:
                await socket.recv()
                ping = asyncio.create_task(presence_ping(socket))
                try:
                    (
                        await client.post("/v1/robots/java-reference/lease", json={})
                    ).raise_for_status()
                    await asyncio.sleep(1.2)
                    body = {
                        "command": "STOP",
                        "idempotency_key": str(uuid4()),
                        "ttl_ms": 5000,
                    }
                    submitted = await client.post(
                        "/v1/robots/java-reference/commands", json=body
                    )
                    submitted.raise_for_status()
                    command_id = submitted.json()["command_id"]
                    duplicate = await client.post(
                        "/v1/robots/java-reference/commands", json=body
                    )
                    assert duplicate.json()["command_id"] == command_id
                    row = await wait_for(
                        client,
                        f"/v1/robots/java-reference/commands/{command_id}",
                        lambda value: value["state"] == "SUCCEEDED",
                    )
                    states = [
                        event["details"]["to"]
                        for event in (
                            await client.get("/v1/robots/java-reference/audit")
                        ).json()
                        if event["command_id"] == command_id
                        and event["action"] == "COMMAND_TRANSITION"
                    ]
                    assert states == [
                        "QUEUED",
                        "SENT",
                        "ACKED",
                        "EXECUTING",
                        "SUCCEEDED",
                    ]
                    output, error = await asyncio.wait_for(
                        java.communicate(), timeout=15
                    )
                    assert java.returncode == 0, error.decode()
                    assert "unique STOP executions=1" in output.decode()
                finally:
                    ping.cancel()
                    await asyncio.gather(ping, return_exceptions=True)
        result = {
            "java_version": 17,
            "command_state": row["state"],
            "transitions": states,
            "unique_stop_executions": 1,
            "client_output": output.decode().strip(),
        }
        target = Path("weekly/week-04/results/java_reference.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result), flush=True)
    except Exception:
        if java is not None and java.returncode is not None:
            output, error = await java.communicate()
            print(error.decode(), file=sys.stderr)
        raise
    finally:
        if java is not None and java.returncode is None:
            stopped = await asyncio.create_subprocess_exec(
                "docker",
                "stop",
                "fleetlink-w04-java-check",
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            await stopped.wait()
            await java.wait()
        gateway.terminate()
        await gateway.wait()


if __name__ == "__main__":
    asyncio.run(main())
