"""Wall-clock spot checks of the modeled route via Week 3's containerized lab."""

import argparse
import asyncio
import json
import os
import time
from collections import Counter
from pathlib import Path

from websockets.asyncio.client import connect

from experiments.load import ROOT, gateway
from scripts import impairment
from simulator.resilience import ResilientRobot
from simulator.run import Point, Scenario


async def check(size, profile, cfg, direct=False):
    port = 18817 if direct else 18801
    if not direct:
        await asyncio.to_thread(impairment.apply, profile)
    async with gateway(True, port, True) as (http, _engine, token, op, _proc):

        async def request(path, data, method="PUT"):
            reply = await http.request(method, "/v1/" + path, json=data)
            reply.raise_for_status()
            return reply.json()

        await request("sites/port", {"name": "Experimental port"})
        await request("zones/yard", {"name": "Yard", "site_id": "port"})
        steps = []
        for i, (x, y) in enumerate(cfg["waypoints"]):
            await request("waypoints/wp" + str(i), {"x": x, "y": y, "zone_id": "yard"})
            steps.append({"waypoint_id": f"wp{i}", "ttl_ms": cfg["ttl_s"] * 1000})
        scenario = Scenario(
            seed=cfg["seed"],
            robot_count=size,
            duration_seconds=120,
            telemetry_hz=5,
            speed_mps=cfg["speed"],
            waypoints=[Point(x=x, y=y) for x, y in cfg["waypoints"]],
            command_safety=True,
        )
        bots = [
            ResilientRobot(
                f"ws://127.0.0.1:{port if direct else 18800}/v1/link",
                token,
                scenario,
                i,
            )
            for i in range(size)
        ]
        missions = {}
        for b in bots:
            b.robot.x = b.robot.y = 0.0
            await request(
                "fleet/robots/" + b.robot_id, {"site_id": "port", "zone_ids": ["yard"]}
            )
            m = await request(
                "missions",
                {"site_id": "port", "name": "One perimeter lap", "steps": steps},
                "POST",
            )
            missions[b.robot_id] = m
        tasks = [asyncio.create_task(b.run()) for b in bots]
        try:
            async with connect(f"ws://127.0.0.1:{port}/v1/console") as socket:
                await socket.send(json.dumps({"token": op}))

                async def frame():
                    data = json.loads(await asyncio.wait_for(socket.recv(), 10))
                    await socket.send(json.dumps({"ack": data["sequence"]}))
                    return data

                ready = time.monotonic()
                signals = warnings = 0
                while time.monotonic() - ready < 12:
                    robots = (await frame())["robots"]
                    if (
                        len(robots) == size
                        and all(r["telemetry"] for r in robots)
                        and time.monotonic() - ready > 3
                    ):
                        break

                async def assign(rid, m):
                    link = "/v1/missions/" + m["mission_id"] + "/assign"
                    response = await http.post(
                        link, json={"robot_id": rid, "version": m["version"]}
                    )
                    return response.status_code

                started = time.monotonic()
                codes = await asyncio.gather(
                    *(assign(k, v) for k, v in missions.items())
                )
                outcomes = Counter()
                while time.monotonic() - started < 32:
                    data = await frame()
                    signals += sum("link_at_risk" in r for r in data["robots"])
                    warnings += sum(bool(r.get("link_at_risk")) for r in data["robots"])
                    outcomes = Counter(m["status"] for m in data["missions"])
                    if (
                        outcomes["FAILED"] + outcomes["SUCCEEDED"] + codes.count(409)
                        == size
                    ):
                        break
                return {
                    "profile": profile["name"],
                    "fleet": size,
                    "status": outcomes,
                    "robot_reasons": Counter(
                        rec["reason"] or rec["status"]
                        for bot in bots
                        if bot.safety
                        for rec in bot.safety.journal.records()
                    ),
                    "assignment_codes": Counter(codes),
                    "observed_s": round(time.monotonic() - started, 2),
                    "scored_robot_frames": signals,
                    "flagged": warnings,
                    "reconnects": sum(b.reconnects for b in bots),
                }
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def run(args):
    os.environ["SCHEDULER_PREFILTER"] = str(args.stage >= 1)
    os.environ["PARALLEL_LEASES"] = str(args.stage >= 2)
    os.environ["HEARTBEAT_READ_AHEAD"] = str(args.stage >= 3)
    cfg = json.loads(Path("experiments/matrix.json").read_text())
    rows = []
    if not args.direct:
        impairment.initialize()
    try:
        for size, d, p in [
            (1, 0, 0),
            (1, 50, 0),
            (1, 100, 0),
            (1, 300, 5),
            (10, 0, 0),
            (25, 0, 0),
        ]:
            if args.direct and (d or p):
                continue
            row = await check(
                size,
                {"name": f"d{d}_p{p}", "latency_ms": d, "loss_percent": p},
                cfg,
                args.direct,
            )
            print(row, flush=True)
            rows.append(row)
            (ROOT / args.output).write_text(json.dumps(rows, indent=2) + "\n")
    finally:
        if not args.direct:
            impairment.clear()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--direct", action="store_true")
    cli.add_argument("--stage", type=int, choices=range(4), default=3)
    cli.add_argument("--output", default="optimized.json")
    asyncio.run(run(cli.parse_args()))
