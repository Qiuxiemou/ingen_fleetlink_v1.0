import argparse
import asyncio
import os
import time
from uuid import uuid4

import httpx
from websockets.asyncio.client import connect

from app.models.protocol import Point, SubmitCommand
from scripts.verify_commands import presence_ping


async def run(args: argparse.Namespace) -> None:
    token = os.getenv("OPERATOR_TOKEN")
    if not token:
        raise ValueError("Set OPERATOR_TOKEN to one configured gateway operator token")
    request = SubmitCommand(
        command=args.command,
        idempotency_key=args.key or str(uuid4()),
        ttl_ms=args.ttl_ms,
        target=Point(x=args.x, y=args.y) if args.command == "MOVE_TO" else None,
    )
    headers = {"Authorization": f"Bearer {token}"}
    websocket_url = args.url.replace("http://", "ws://", 1).replace(
        "https://", "wss://", 1
    )
    async with (
        httpx.AsyncClient(base_url=args.url, headers=headers, timeout=5) as client,
        connect(
            f"{websocket_url}/v1/operators/presence", additional_headers=headers
        ) as socket,
    ):
        await socket.recv()
        heartbeat = asyncio.create_task(presence_ping(socket))
        acquired = False
        try:
            response = await client.post(
                f"/v1/robots/{args.robot_id}/lease", json={"ttl_seconds": 15}
            )
            response.raise_for_status()
            acquired = True
            response = await client.post(
                f"/v1/robots/{args.robot_id}/commands",
                json=request.model_dump(mode="json"),
            )
            response.raise_for_status()
            row = response.json()
            print(response.text, flush=True)
            next_renew = time.monotonic() + 5
            while row["state"] not in {"SUCCEEDED", "FAILED", "EXPIRED", "CANCELLED"}:
                if time.monotonic() >= next_renew:
                    renewed = await client.post(
                        f"/v1/robots/{args.robot_id}/lease", json={"ttl_seconds": 15}
                    )
                    renewed.raise_for_status()
                    next_renew = time.monotonic() + 5
                await asyncio.sleep(0.1)
                response = await client.get(
                    f"/v1/robots/{args.robot_id}/commands/{row['command_id']}"
                )
                response.raise_for_status()
                row = response.json()
            print(response.text, flush=True)
            if row["state"] != "SUCCEEDED":
                raise RuntimeError(f"Command ended as {row['state']}: {row['reason']}")
        finally:
            if acquired:
                try:
                    await client.delete(f"/v1/robots/{args.robot_id}/lease")
                except httpx.HTTPError:
                    pass
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Submit one command with an operator presence and renewed lease"
    )
    parser.add_argument("robot_id")
    parser.add_argument("command", choices=["MOVE_TO", "STOP", "DOCK"])
    parser.add_argument("--x", type=float)
    parser.add_argument("--y", type=float)
    parser.add_argument("--ttl-ms", type=int, default=5000)
    parser.add_argument("--key")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    if args.command == "MOVE_TO" and (args.x is None or args.y is None):
        parser.error("MOVE_TO requires --x and --y")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
