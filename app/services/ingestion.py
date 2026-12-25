"""Group writes, with one outstanding request per link and a post-commit receipt."""

import asyncio
import json
import logging
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError

from app.core import metrics
from app.models.protocol import Telemetry
from app.services import missions
from app.services.robots import RobotSession

logger = logging.getLogger("fleetlink.ingest")

# Explicit column names keep site provisioning out of the upsert.
UPSERT = text("""
INSERT INTO robots (robot_id, platform, capabilities, link_state, battery, last_seen)
SELECT robot_id,platform,capabilities,link_state,battery,last_seen
FROM jsonb_populate_recordset(null::robots, CAST(:rows AS jsonb))
ORDER BY robot_id
ON CONFLICT (robot_id) DO UPDATE SET
 platform=excluded.platform, capabilities=excluded.capabilities, link_state=excluded.link_state,
 battery=excluded.battery, last_seen=excluded.last_seen
""")
INSERT = text("""
INSERT INTO telemetry_samples (sample_id,robot_id,session_id,sample_seq,captured_at,
 received_at,x,y,theta,velocity,battery,mode,replayed)
SELECT s.sample_id,s.robot_id,s.session_id,s.sample_seq,s.captured_at,s.received_at,
 s.x,s.y,s.theta,s.velocity,s.battery,s.mode,s.replayed
FROM jsonb_populate_recordset(null::telemetry_samples, CAST(:rows AS jsonb)) s
JOIN robots r ON r.robot_id=s.robot_id
LEFT JOIN retention_policies p ON p.platform=r.platform
WHERE s.captured_at BETWEEN s.received_at -
 coalesce(p.raw_days,case when r.platform='fari' then 1 else 7 end)*interval '1 day'
 AND s.received_at + interval '2 seconds'
ON CONFLICT (robot_id,session_id,sample_seq) DO NOTHING
""")


def write(rows: list[tuple[dict, dict | None]]) -> None:
    store = missions.store
    store.ensure()
    robots = {r["robot_id"]: r for r, _ in rows}
    samples = [s for _, s in rows if s is not None]
    with store.lock, store.engine.begin() as db:
        db.execute(UPSERT, {"rows": json.dumps(list(robots.values()))})
        if samples:
            db.execute(INSERT, {"rows": json.dumps(samples)})
    metrics.batches.observe(len(rows))


class Writer:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[tuple[dict, dict | None, asyncio.Future[None]]] = (
            asyncio.Queue(512)
        )

    async def persist(
        self, r: RobotSession, s: Telemetry | None = None, stamp: datetime | None = None
    ) -> None:
        now = datetime.now(UTC).isoformat()
        latest = r.telemetry
        if s is not None and (
            (s.sample_seq is not None and s.sample_seq > r.last_sample_seq)
            or (
                s.sample_seq is None
                and (
                    not r.telemetry_sent_at or (stamp and stamp >= r.telemetry_sent_at)
                )
            )
        ):
            latest = s
        robot = {
            "robot_id": r.robot_id,
            "platform": r.platform,
            "capabilities": r.capabilities,
            "link_state": r.quality.update(r.connected),
            "last_seen": now,
            "battery": (
                latest.battery
                if latest
                else (r.latest_event.battery if r.latest_event else 0.0)
            ),
        }
        sample = None
        if s and stamp:
            sample = {
                "sample_id": str(uuid4()),
                "robot_id": r.robot_id,
                "session_id": str(r.session_id),
                "sample_seq": s.sample_seq,
                "captured_at": stamp.isoformat(),
                "received_at": now,
                "x": s.pose.x,
                "y": s.pose.y,
                "theta": s.pose.theta,
                "velocity": s.velocity,
                "battery": s.battery,
                "mode": s.mode,
                "replayed": s.replayed,
            }
        receipt: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        await self.queue.put((robot, sample, receipt))
        await receipt

    async def run(self) -> None:
        while True:
            items = [await self.queue.get()]
            await asyncio.sleep(0.004)
            while len(items) < 256 and not self.queue.empty():
                items.append(self.queue.get_nowait())
            await self.flush(items)

    async def flush(
        self, items: list[tuple[dict, dict | None, asyncio.Future[None]]]
    ) -> None:
        try:
            await asyncio.to_thread(write, [(r, s) for r, s, _ in items])
        except (SQLAlchemyError, ValueError, TypeError) as exc:
            # Isolate malformed records. A database outage must not multiply retries.
            if len(items) > 1 and isinstance(
                exc, (DataError, IntegrityError, TypeError, ValueError)
            ):
                mid = len(items) // 2
                await self.flush(items[:mid])
                await self.flush(items[mid:])
                return
            logger.warning(
                "Ingestion transaction failed for %d observations", len(items)
            )
            for _, _, receipt in items:
                if not receipt.done():
                    receipt.set_exception(SQLAlchemyError("Ingestion failed"))
        else:
            for _, _, receipt in items:
                if not receipt.done():
                    receipt.set_result(None)
