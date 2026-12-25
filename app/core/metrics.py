"""Process-local metrics for a single gateway. Never label with user or robot IDs."""

import time
from collections import Counter as Counts

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from sqlalchemy import Engine, event
from sqlalchemy.orm import Session
from starlette.responses import Response

handshakes = Counter("fleetlink_handshakes", "Successful robot handshakes", ["kind"])
messages = Counter("fleetlink_messages", "Validated inbound frames", ["type"])
outcomes = Counter(
    "fleetlink_command_outcomes", "Committed terminal transitions", ["state"]
)
conflicts = Counter("fleetlink_assignment_conflicts", "Rejected mission assignments")
states = Gauge("fleetlink_robots", "Last known robot count by link state", ["state"])
rtt = Histogram(
    "fleetlink_heartbeat_rtt_seconds", "Gateway probe to heartbeat acknowledgement"
)
fanout = Histogram("fleetlink_fanout_seconds", "Snapshot sample to console frame send")
db_latency = Histogram(
    "fleetlink_db_seconds",
    "Successful database cursor execution in seconds",
    buckets=(0.0005, 0.001, 0.002, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 3),
)
batches = Histogram(
    "fleetlink_ingest_batch_size",
    "Committed ingest records per transaction",
    buckets=(1, 2, 5, 10, 20, 50, 100, 250, 500),
)
loop_delay = Histogram("fleetlink_loop_delay_seconds", "Event loop wake-up delay")


@event.listens_for(Engine, "before_cursor_execute")
def before(conn, cursor, statement, parameters, context, many):
    context.fleet_started = time.perf_counter()


@event.listens_for(Engine, "after_cursor_execute")
def after(conn, cursor, statement, parameters, context, many):
    db_latency.observe(time.perf_counter() - context.fleet_started)


@event.listens_for(Session, "after_commit")
def committed(db):
    for state in db.info.pop("fleet_outcomes", []):
        outcomes.labels(state).inc()


@event.listens_for(Session, "after_rollback")
def discard(db):
    db.info.pop("fleet_outcomes", None)


async def scrape() -> Response:
    from app.services.robots import registry

    counts = Counts(r.quality.update(r.connected) for r in registry.robots.values())
    for state in ("ONLINE", "DEGRADED", "OFFLINE"):
        states.labels(state).set(counts[state])
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})
