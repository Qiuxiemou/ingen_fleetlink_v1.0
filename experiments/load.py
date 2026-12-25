"""Run on loopback against a disposable schema in FLEETLINK_TEST_DATABASE_URL."""

import argparse
import asyncio
import json
import os
import platform
import secrets
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import psutil
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from websockets.asyncio.client import connect

from scripts.measure_links import percentile
from simulator.resilience import ResilientRobot
from simulator.run import Point, Scenario

ROOT = Path("weekly/week-07/results")
API = "http://127.0.0.1:18817"
WS = API.replace("http", "ws")


@asynccontextmanager
async def gateway(batch, port=18817, predict=False):
    base = make_url(os.environ["FLEETLINK_TEST_DATABASE_URL"])
    engine = create_engine(base)
    schema = "load_" + uuid4().hex
    token, operator = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    with engine.begin() as db:
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = base.update_query_dict({"options": "-csearch_path=" + schema})
    scoped = create_engine(url)
    env = {
        **os.environ,
        "DATABASE_URL": url.render_as_string(hide_password=False),
        "ROBOT_DEV_TOKEN": token,
        "OPERATOR_TOKENS": json.dumps({"observer": operator}),
        "BATCH_INGEST": str(batch),
        "FLEET_STORE_ENABLED": "true",
        "LAB_PROBES": "false",
        "LINK_PREDICTOR_ENABLED": str(predict),
    }
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "0.0.0.0" if port == 18801 else "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
            "--no-access-log",
            env=env,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}",
                headers={"Authorization": "Bearer " + operator},
                timeout=12,
            ) as http:
                for _ in range(100):
                    if proc.returncode is not None:
                        raise RuntimeError("Gateway failed to start")
                    try:
                        if (await http.get("/readyz")).is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("Gateway not ready")
                (await http.get("/v1/rules")).raise_for_status()
                process = psutil.Process(proc.pid)
                children = [
                    p
                    for p in process.children(recursive=True)
                    if "python" in p.name().lower()
                ]
                yield http, scoped, token, operator, (
                    children[-1] if children else process
                )
        finally:
            if proc.returncode is None:
                proc.terminate()
            await proc.wait()
    finally:
        scoped.dispose()
        with engine.begin() as db:
            db.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def trace(pid, seconds):
    with tempfile.TemporaryDirectory() as d:
        output = Path(d) / "trace.txt"
        cmd = [
            str(
                Path(sys.executable).parent
                / ("py-spy.exe" if os.name == "nt" else "py-spy")
            ),
            "record",
            "-p",
            str(pid),
            "-d",
            str(seconds),
            "-r",
            "40",
            "--format",
            "raw",
            "-o",
            str(output),
        ]
        result = subprocess.run(
            cmd, check=False, capture_output=True, timeout=seconds + 20
        )
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors="replace"))
        counts = Counter()
        total = 0
        for line in output.read_text(encoding="utf8").splitlines():
            stack, n = line.rsplit(" ", 1)
            total += int(n)
            for keyword in [
                "ingest",
                "dispatch",
                "_run_once",
                "execute",
                "process (",
                "snapshot",
                "jsonable_encoder",
                "_do_execute",
                "to_thread",
                "_write",
                "send_json",
                "_process_events",
                "_compile",
                "_flush",
                "_handle_events",
                "parse",
                "json",
                "commit",
                "_receive",
            ]:
                if keyword in stack:
                    counts[keyword] += int(n)
        return {
            "active_thread_samples": total,
            "stack_substrings_overlap": dict(counts),
        }


async def console(operator, stats):
    seen = {}
    async with connect(WS + "/v1/console", max_size=8_000_000) as socket:
        await socket.send(json.dumps({"token": operator}))
        while True:
            frame = json.loads(await socket.recv())
            now = time.time()
            if stats["collect"]:
                stats["frames"] += 1
                for r in frame["robots"]:
                    stamp = r["received_at"]
                    if stamp and stamp != seen.get(r["robot_id"]):
                        stats["ages"].append(
                            1000 * (now - datetime.fromisoformat(stamp).timestamp())
                        )
                        seen[r["robot_id"]] = stamp
            await socket.send(json.dumps({"ack": frame["sequence"]}))


async def snapshot(http, engine):
    response = await http.get("/metrics")
    response.raise_for_status()
    msgs = sum(
        float(line.split()[-1])
        for line in response.text.splitlines()
        if line.startswith("fleetlink_messages_total{")
    )
    with engine.connect() as c:
        rows = c.scalar(text("SELECT count(*) FROM telemetry_samples"))
    return msgs, rows, time.perf_counter()


async def measure(size, seconds, batch, profile):
    async with gateway(batch) as (http, engine, token, operator, proc):
        scenario = Scenario(
            seed=17,
            robot_count=size,
            duration_seconds=seconds + 90,
            telemetry_hz=5,
            speed_mps=1,
            waypoints=[Point(x=0, y=0), Point(x=3, y=0)],
            robot_prefix="Scale",
        )
        stats = {"collect": False, "frames": 0, "ages": []}
        viewers = [asyncio.create_task(console(operator, stats)) for _ in range(3)]
        robots = [
            ResilientRobot(WS + "/v1/link", token, scenario, i) for i in range(size)
        ]
        tasks = []
        try:
            await asyncio.sleep(0.5)
            start = time.perf_counter()
            for i, robot in enumerate(robots):
                tasks.append(asyncio.create_task(robot.run()))
                if i % 10 == 9:
                    await asyncio.sleep(0.02)
            while time.perf_counter() - start < 12 and not all(
                r.session_id for r in robots
            ):
                await asyncio.sleep(0.01)
            handshakes = sum(r.session_id is not None for r in robots)
            ramp = time.perf_counter() - start
            await asyncio.sleep(3)
            stats["collect"] = True
            msg0, row0, t0 = await snapshot(http, engine)
            proc.cpu_percent()
            rss, connected = [], []
            spy = (
                asyncio.create_task(asyncio.to_thread(trace, proc.pid, seconds - 2))
                if profile
                else None
            )
            while time.perf_counter() - t0 < seconds:
                rss.append(proc.memory_info().rss)
                connected.append(sum(r.connected for r in robots))
                await asyncio.sleep(0.2)
            msg1, row1, t1 = await snapshot(http, engine)
            stats["collect"] = False
            cpu = proc.cpu_percent()
            for task in tasks + viewers:
                if task.done():
                    task.result()
            duration = t1 - t0
            with engine.connect() as db:
                plan = list(
                    db.scalars(
                        text(
                            "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM telemetry_samples WHERE robot_id='Scale-0001' ORDER BY captured_at DESC, sample_id DESC LIMIT 50"
                        )
                    )
                )
                upsert = list(
                    db.scalars(
                        text(
                            "EXPLAIN (ANALYZE, BUFFERS) INSERT INTO telemetry_samples SELECT * FROM telemetry_samples LIMIT 1 ON CONFLICT DO NOTHING"
                        )
                    )
                )
            row = {
                "batch": batch,
                "size": size,
                "consoles": len(viewers),
                "handshakes": handshakes,
                "connections_s": round(handshakes / ramp, 2),
                "min_connected": min(connected),
                "peak_connected": max(connected),
                "window_s": round(duration, 2),
                "messages_s": round((msg1 - msg0) / duration, 2),
                "rows_s": round((row1 - row0) / duration, 2),
                "gateway_cpu_pct": cpu,
                "peak_rss_mib": round(max(rss) / 2**20, 2),
                "frames": stats["frames"],
                "observations": len(stats["ages"]),
                "fanout_p95_ms": percentile(stats["ages"], 0.95),
                "reconnections": sum(r.reconnects for r in robots),
                "history_plan": plan,
                "conflict_plan": upsert,
            }
            if spy:
                row["py_spy"] = await spy
            return row
        finally:
            for task in tasks + viewers:
                task.cancel()
            await asyncio.gather(*tasks, *viewers, return_exceptions=True)


async def main(args):
    ROOT.mkdir(parents=True, exist_ok=True)
    result = {
        "host": platform.platform(),
        "python": platform.python_version(),
        "cpu": platform.processor(),
        "logical": os.cpu_count(),
        "ram_gib": round(psutil.virtual_memory().total / 2**30, 1),
        "utc": datetime.now(UTC).isoformat(),
        "runs": [],
    }
    for size in args.sizes:
        row = await measure(
            size,
            args.seconds,
            not args.serial,
            args.profile and size == max(args.sizes),
        )
        print({k: v for k, v in row.items() if not k.endswith("plan")}, flush=True)
        result["runs"].append(row)
        (ROOT / args.output).write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[50, 100, 250])
    parser.add_argument("--output", default="load.json")
    parser.add_argument("--serial", action="store_true")
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--seconds", type=int, default=15)
    asyncio.run(main(parser.parse_args()))
