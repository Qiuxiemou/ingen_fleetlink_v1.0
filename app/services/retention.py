import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.services.missions import store

logger = logging.getLogger("fleetlink.retention")


def run_retention(dry_run: bool = True, now: datetime | None = None) -> dict:
    store.ensure()
    now = now or datetime.now(UTC)
    result: dict = {"dry_run": dry_run, "as_of": now.isoformat(), "platforms": []}
    with store.engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("SELECT pg_advisory_xact_lock(482749105)"))
            policies = list(
                connection.execute(
                    text(
                        "SELECT * FROM retention_policies ORDER BY platform FOR UPDATE"
                    )
                ).mappings()
            )
            for policy in policies:
                # Whole-minute cutoff prevents partially deleting an aggregate bucket.
                cutoff = (now - timedelta(days=policy["raw_days"])).replace(
                    second=0, microsecond=0
                )
                aggregate_cutoff = (
                    now - timedelta(days=policy["rollup_days"])
                ).replace(second=0, microsecond=0)
                params = {
                    "platform": policy["platform"],
                    "cutoff": cutoff,
                    "aggregate_cutoff": aggregate_cutoff,
                }
                connection.execute(
                    text(
                        """INSERT INTO telemetry_rollups
                  (robot_id,bucket_at,sample_count,x_sum,y_sum,battery_sum,velocity_sum,battery_min,battery_max)
                  SELECT t.robot_id,date_bin(INTERVAL '1 minute',captured_at,TIMESTAMPTZ '1970-01-01'),
                  count(*),sum(x),sum(y),sum(t.battery),sum(t.velocity),min(t.battery),max(t.battery)
                  FROM telemetry_samples t JOIN robots r USING(robot_id)
                  WHERE r.platform=:platform AND captured_at<:cutoff AND captured_at>=:aggregate_cutoff
                  GROUP BY t.robot_id,2
                  ON CONFLICT(robot_id,bucket_at) DO UPDATE SET
                  sample_count=telemetry_rollups.sample_count+excluded.sample_count,
                  x_sum=telemetry_rollups.x_sum+excluded.x_sum,y_sum=telemetry_rollups.y_sum+excluded.y_sum,
                  battery_sum=telemetry_rollups.battery_sum+excluded.battery_sum,
                  velocity_sum=telemetry_rollups.velocity_sum+excluded.velocity_sum,
                  battery_min=least(telemetry_rollups.battery_min,excluded.battery_min),
                  battery_max=greatest(telemetry_rollups.battery_max,excluded.battery_max)"""
                    ),
                    params,
                )
                raw = connection.execute(
                    text(
                        "DELETE FROM telemetry_samples t USING robots r WHERE t.robot_id=r.robot_id AND r.platform=:platform AND t.captured_at<:cutoff"
                    ),
                    params,
                ).rowcount
                rollups = connection.execute(
                    text(
                        "DELETE FROM telemetry_rollups t USING robots r WHERE t.robot_id=r.robot_id AND r.platform=:platform AND t.bucket_at<:aggregate_cutoff"
                    ),
                    params,
                ).rowcount
                events = connection.execute(
                    text(
                        "DELETE FROM events e USING robots r WHERE e.robot_id=r.robot_id AND r.platform=:platform AND e.captured_at<:cutoff"
                    ),
                    params,
                ).rowcount
                result["platforms"].append(
                    {
                        "platform": policy["platform"],
                        "raw_deleted": raw,
                        "rollups_deleted": rollups,
                        "events_deleted": events,
                        "raw_cutoff": cutoff.isoformat(),
                        "rollup_cutoff": aggregate_cutoff.isoformat(),
                    }
                )
            if dry_run:
                transaction.rollback()
            else:
                transaction.commit()
        except BaseException:
            transaction.rollback()
            raise
    logger.info("retention completed", extra={"retention": result})
    return result
