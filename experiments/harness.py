"""Seeded virtual-time trials. Network events are modeled, robot admission and motion are real simulator code."""

import argparse
import asyncio
import csv
import gzip
import heapq
import json
import random
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import count, product
from pathlib import Path
from uuid import UUID

from app.models.protocol import Command, Point
from app.services.link_predictor import FEATURES
from app.services.link_quality import OFFLINE_SECONDS, LinkQuality
from simulator.command_safety import CommandJournal, CommandSafety
from simulator.run import Robot, Scenario

BASE = datetime(2026, 1, 1, tzinfo=UTC)
DT = 0.05
ROOT = Path("weekly/week-07/results")


def windows(history, offline, seconds):
    """Samples at one-second intervals on a seeded phase. Never mark right-censored negatives."""
    for t, features in history:
        if t + 10 > seconds:
            continue
        first = next((v for v in offline if t < v <= t + 10), None)
        yield [
            t,
            *[round(f, 5) for f in features],
            int(first is not None),
            round(first - t, 3) if first is not None else "",
        ]


def simulate(config, name, delay, loss, scenario, index, seed):
    rng = random.Random(seed)
    start = config["dispatch_at"]
    end = config["seconds"]
    outage = rng.randint(9, 24) if name in ("fade", "sudden") else end + 20
    peak = rng.randint(12, 24)
    phase = rng.randrange(20)
    blackout_end = outage + 5
    lease = UUID(int=1)
    bot = Robot.seeded(scenario, index)
    bot.x = bot.y = 0
    now = 0.0
    journal = CommandJournal()
    safety = CommandSafety(
        bot, journal, monotonic=lambda: now, wall=lambda: BASE + timedelta(seconds=now)
    )
    quality = LinkQuality(0)
    events = []
    serial = count()
    tail = [0.0, 0.0]
    # One 400-byte telemetry frame per peer in a synchronous burst.
    ahead = index * 400 * 8 / (config["uplink_mbps"] * 1e6)

    def send(t, kind, value, down=False):
        if outage <= t < blackout_end:
            return
        fade = max(0, min(1, (t - outage + 7) / 7)) if name == "fade" else 0
        if name == "recovery":
            fade = max(0, 1 - abs(t - peak) / 7)
        latency = (delay + fade * 300) * 0.001
        retry = rng.random() < (loss / 100 + 0.12 * fade)
        # Approximate ordered transport: a lost segment stalls following frames.
        wait = latency + rng.uniform(0.0005, 0.002) + (0 if down else ahead)
        arrival = max(tail[down], t + wait + (0.2 if retry else 0))
        tail[down] = arrival
        if not outage <= arrival < blackout_end:
            heapq.heappush(events, (arrival, next(serial), kind, value))

    step = 0
    dispatch = float(start)
    completed = None
    rtts = []
    expired = deadman = reconnects = 0
    stale = 0
    last_ack = 0.0
    offline = []
    connected = True
    latest = None
    depth = 0
    acked = 0
    history = []
    failed = ""
    samples = 0
    probes = set()
    for tick in range(end * 20 + 1):
        boundary = tick / 20
        while events and events[0][0] <= boundary:
            now, _, kind, data = heapq.heappop(events)
            if kind == "ping":
                quality.heartbeat(now)
                send(now, "clock", (data, safety.wall()), True)
            elif kind == "clock":
                last_ack = now
                safety.observe_clock(
                    data[1], BASE + timedelta(seconds=data[0]), data[0]
                )
            elif kind == "probe":
                send(now, "echo", data)
            elif kind == "echo" and data in probes:
                probes.remove(data)
                quality.heartbeat(now)
                quality.observe_rtt((now - data) * 1000)
            elif kind == "sample":
                latest, depth, seq = data
                send(now, "receipt", seq, True)
            elif kind == "receipt":
                acked = max(acked, data)
            elif kind == "command":
                acks, results = safety.accept(data)
                issued = (data.issued_at - BASE).total_seconds()
                if acks:
                    send(now, "ack", issued)
                if results:
                    expired += int(results[0].status == "expired")
                    failed = results[0].reason or results[0].status
            elif kind == "ack":
                rtts.append(round((now - data) * 1000, 2))
            elif kind == "done" and not failed:
                step += 1
                if step == len(scenario.waypoints):
                    completed = round(now - start, 4)
                else:
                    dispatch = now + 0.1
        now = boundary
        if connected and now - quality.last_heartbeat >= OFFLINE_SECONDS:
            offline.append(now)
            connected = False
            events.clear()
            probes.clear()
            if completed is None:
                failed = failed or "OFFLINE"
        if not connected and now >= blackout_end + 0.2:
            connected = True
            reconnects += 1
            quality = LinkQuality(now)
            last_ack = now
            # Compact the replay drain to the first fresh sample.
            acked = samples
        if connected:
            if tick % 20 == 0:
                send(now, "ping", now)
                send(now, "probe", now, True)
                probes.add(now)
            for stamp in list(probes):
                if now - stamp >= OFFLINE_SECONDS:
                    probes.remove(stamp)
                    quality.probe_misses.append(1)
            if tick % 4 == 0:
                samples += 1
                send(now, "sample", (now, samples - acked, samples))
            if now >= dispatch and completed is None and not failed:
                issued = safety.wall()
                cmd = Command(
                    command_id=UUID(int=step + 10),
                    idempotency_key=str(step),
                    command="MOVE_TO",
                    target=scenario.waypoints[step],
                    issued_at=issued,
                    expires_at=issued + timedelta(seconds=config["ttl_s"]),
                    lease_id=lease,
                    lease_expires_at=BASE + timedelta(seconds=60),
                )
                send(now, "command", cmd, True)
                dispatch = float("inf")
            if (
                index == scenario.seed % scenario.robot_count
                and tick % 20 == phase
                and now >= 2
            ):
                history.append((now, quality.features(now, depth)))
        if now >= start and (not connected or latest is None or now - latest >= 2.5):
            stale += 1
        if bot.command and now - last_ack >= OFFLINE_SECONDS:
            safety.hold("HEARTBEAT_ACK_TIMEOUT")
            deadman += 1
            failed = failed or "DEADMAN"
        if bot.command:
            _, results = safety.advance(DT)
            for result in results:
                if result.status == "completed":
                    send(now, "done", None)
                else:
                    expired += int(result.status == "expired")
                    failed = failed or result.reason or result.status
    violations = sum(
        bool(r["started_at"])
        and datetime.fromisoformat(r["started_at"])
        >= datetime.fromisoformat(r["expires_at"])
        for r in journal.records()
    )
    journal.close()
    return (
        completed,
        rtts,
        expired,
        deadman,
        reconnects,
        round(stale * DT, 2),
        violations,
        failed,
        list(windows(history, offline, end)),
    )


def trial(config, profile, size, rep):
    name, delay, loss = profile
    seed = config["seed"] + rep
    ident = f"{name}-{size}-{rep}"
    scenario = Scenario(
        seed=seed,
        robot_count=size,
        duration_seconds=config["seconds"],
        telemetry_hz=5,
        speed_mps=config["speed"],
        waypoints=[Point(x=x, y=y) for x, y in config["waypoints"]],
        command_safety=True,
    )
    # Paired seeds across profiles. All views of a replicate stay in one split.
    results = [
        simulate(config, name, delay, loss, scenario, i, f"{seed}/{size}/{i}")
        for i in range(size)
    ]
    times = [r[0] for r in results if r[0] is not None]
    return [
        ident,
        rep,
        seed,
        name,
        size,
        len(times),
        sum(times),
        *[sum(r[k] for r in results) for k in range(2, 7)],
        sum(r[7] == "CLOCK_UNCERTAIN" for r in results),
        json.dumps([t for r in results for t in r[1]]),
    ], [[ident, rep, *w] for w in results[seed % size][-1]]


def block(config, profile, size):
    return [trial(config, profile, size, i) for i in range(config["repeats"])]


async def run(config, folder, workers):
    profiles = [
        (f"d{d}_p{p}", d, p)
        for d, p in product(config["one_way_ms"], config["loss_percent"])
    ] + [(k, 0, 0) for k in config["extra"]]
    folder.mkdir(parents=True, exist_ok=True)
    with (
        ProcessPoolExecutor(workers) as pool,
        gzip.open(folder / "trials.csv.gz", "wt", newline="") as f,
        gzip.open(folder / "windows.csv.gz", "wt", newline="") as g,
    ):
        out, observed = csv.writer(f), csv.writer(g)
        out.writerow(
            [
                "trial",
                "rep",
                "seed",
                "profile",
                "fleet",
                "completed",
                "total_s",
                "expired",
                "deadman",
                "reconnects",
                "stale_s",
                "violations",
                "clock_rejects",
                "rtt_ms",
            ]
        )
        observed.writerow(["trial", "rep", "t", *FEATURES, "offline", "lead_s"])
        jobs = [
            asyncio.get_running_loop().run_in_executor(pool, block, config, p, n)
            for p, n in product(profiles, config["sizes"])
        ]
        for job in jobs:
            rows = await job
            for record, samples in rows:
                out.writerow(record)
                observed.writerows(samples)
            print(rows[0][0][3:5], len(rows), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--config", type=Path, default=Path("experiments/matrix.json"))
    cli.add_argument("--out", type=Path, default=ROOT)
    cli.add_argument("--workers", type=int, default=4)
    args = cli.parse_args()
    asyncio.run(run(json.loads(args.config.read_text()), args.out, args.workers))
