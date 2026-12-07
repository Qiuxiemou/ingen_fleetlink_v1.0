"""Deterministic, synthetic multi-site data. Never deletes existing rows."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.commands import AuditRow, CommandRow
from app.db.fleet import (
    AssignmentRow,
    EventRow,
    MissionRow,
    MissionStepRow,
    RobotRow,
    SiteRow,
    WaypointRow,
    ZoneGrantRow,
    ZoneRow,
)
from app.services.missions import insert_for, store


def uid(value: str) -> str:
    return str(uuid5(NAMESPACE_URL, "fleetlink-synthetic/" + value))


def seed(
    days: int = 14,
    robots: int = 30,
    sites: int = 3,
    mission_count: int = 3000,
    interval: int = 60,
    namespace: str = "seed",
    end_at: datetime | None = None,
) -> dict:
    store.ensure()
    end = (end_at or datetime.now(UTC)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start = end - timedelta(days=days)
    with Session(store.engine) as session, session.begin():
        # Namespaces allow independent datasets; reruns use stable identities.
        for i in range(sites):
            site_id, zone_id = f"{namespace}-site-{i}", f"{namespace}-zone-{i}"
            session.execute(
                insert_for(session, SiteRow)
                .values(site_id=site_id, name=f"Synthetic site {i}")
                .on_conflict_do_nothing()
            )
            session.execute(
                insert_for(session, ZoneRow)
                .values(zone_id=zone_id, site_id=site_id, name="Synthetic patrol area")
                .on_conflict_do_nothing()
            )
            for step in range(4):
                session.execute(
                    insert_for(session, WaypointRow)
                    .values(
                        waypoint_id=f"{namespace}-p-{i}-{step}",
                        zone_id=zone_id,
                        x=float(step % 2 * 8),
                        y=float(step // 2 * 6),
                    )
                    .on_conflict_do_nothing()
                )
        for i in range(robots):
            robot_id = f"{namespace}-robot-{i:04d}"
            session.execute(
                insert_for(session, RobotRow)
                .values(
                    robot_id=robot_id,
                    site_id=f"{namespace}-site-{i % sites}",
                    platform="fari" if i % 10 == 9 else "rover",
                    capabilities=["commands-v1", "simulated-motion", "resilience-v1"],
                    battery=80,
                    link_state="OFFLINE",
                    last_seen=end,
                )
                .on_conflict_do_nothing()
            )
            store._lease(session, robot_id)
            session.execute(
                insert_for(session, ZoneGrantRow)
                .values(robot_id=robot_id, zone_id=f"{namespace}-zone-{i % sites}")
                .on_conflict_do_nothing()
            )
        existing = set(
            session.scalars(
                select(MissionRow.mission_id).where(
                    MissionRow.name.like(f"{namespace} synthetic %")
                )
            )
        )
        for i in range(mission_count):
            mission_id = uid(f"{namespace}/mission/{i}")
            if mission_id in existing:
                continue
            robot_index = i % robots
            robot_id = f"{namespace}-robot-{robot_index:04d}"
            at = start + timedelta(seconds=i * max(1, days * 86400 // mission_count))
            status = "SUCCEEDED" if i % 5 else "CANCELLED"
            mission = MissionRow(
                mission_id=mission_id,
                site_id=f"{namespace}-site-{robot_index % sites}",
                name=f"{namespace} synthetic {i}",
                kind="ONESHOT",
                status=status,
                required_capabilities=["commands-v1", "simulated-motion"],
                min_battery=20,
                current_step=4 if status == "SUCCEEDED" else 0,
                completed_cycles=0,
                version=3,
                created_at=at,
                updated_at=at + timedelta(seconds=60),
            )
            session.add(mission)
            session.flush()
            for step in range(4):
                session.add(
                    MissionStepRow(
                        step_id=uid(f"{mission_id}/step/{step}"),
                        mission_id=mission_id,
                        waypoint_id=f"{namespace}-p-{robot_index % sites}-{step}",
                        step_order=step,
                        ttl_ms=30000,
                    )
                )
            assignment_id = uid(mission_id + "/assignment")
            session.add(
                AssignmentRow(
                    assignment_id=assignment_id,
                    mission_id=mission_id,
                    robot_id=robot_id,
                    status=status,
                    actor="synthetic-seed",
                    assigned_at=at,
                    ended_at=at + timedelta(seconds=60),
                )
            )
            session.flush()
            command_id = uid(mission_id + "/command")
            session.add(
                CommandRow(
                    command_id=command_id,
                    robot_id=robot_id,
                    assignment_id=assignment_id,
                    operator_id="synthetic-seed",
                    lease_id=uid(assignment_id),
                    idempotency_key=command_id,
                    kind="MOVE_TO",
                    target={"x": 8, "y": 6},
                    ttl_ms=30000,
                    issued_at=at,
                    expires_at=at + timedelta(seconds=30),
                    state=status,
                    robot_status="completed" if status == "SUCCEEDED" else "cancelled",
                    mission_result_applied=True,
                    attempts=1,
                )
            )
            session.flush()
            session.add(
                AuditRow(
                    robot_id=robot_id,
                    command_id=command_id,
                    actor="synthetic-seed",
                    action="SYNTHETIC_RESULT",
                    at=at,
                    details={"synthetic": True, "mission_id": mission_id},
                )
            )
            session.add(
                EventRow(
                    event_id=uid(mission_id + "/event"),
                    robot_id=robot_id,
                    captured_at=at,
                    event_type="SYNTHETIC_MISSION_RESULT",
                    payload={"synthetic": True, "status": status},
                )
            )
    with store.engine.begin() as connection:
        # Time-major insertion resembles append-only ingestion and makes BRIN behavior meaningful.
        result = connection.execute(
            text("""INSERT INTO telemetry_samples
          (sample_id,robot_id,session_id,sample_seq,captured_at,received_at,x,y,theta,velocity,battery,mode,replayed)
          SELECT md5(:namespace||'/'||r.robot_id||'/'||extract(epoch from g.t)::text)::uuid::text,
          r.robot_id,md5(:namespace||'/'||r.robot_id)::uuid::text,
          (extract(epoch from g.t-CAST(:start AS timestamptz))/:interval)::bigint+1,
          g.t,g.t+INTERVAL '30 milliseconds',
          mod(extract(epoch from g.t)::numeric,800)/100,
          mod(extract(epoch from g.t)::numeric,600)/100,0,1.2,
          20+mod(extract(epoch from g.t)::numeric,800)/10,'PATROL',false
          FROM generate_series(CAST(:start AS timestamptz),CAST(:end AS timestamptz)-INTERVAL '1 second',
          make_interval(secs=>:interval)) AS g(t)
          CROSS JOIN robots r WHERE r.robot_id LIKE :prefix AND r.platform='rover'
          ORDER BY g.t,r.robot_id ON CONFLICT DO NOTHING"""),
            {
                "namespace": namespace,
                "start": start,
                "end": end,
                "interval": interval,
                "prefix": namespace + "-robot-%",
            },
        )
        count = result.rowcount
    with store.engine.begin() as connection:
        connection.execute(
            text(
                "SELECT brin_summarize_new_values('ix_telemetry_captured_brin'::regclass)"
            )
        )
    return {
        "namespace": namespace,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "sites": sites,
        "robots": robots,
        "missions": mission_count,
        "new_telemetry_samples": count,
        "sample_interval_seconds": interval,
        "fari_pose_samples": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--robots", type=int, default=30)
    parser.add_argument("--sites", type=int, default=3)
    parser.add_argument("--missions", type=int, default=3000)
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--namespace", default="seed")
    parser.add_argument(
        "--end",
        type=lambda value: datetime.fromisoformat(value).replace(tzinfo=UTC),
        help="Exclusive UTC date, e.g. 2026-12-07; repeat this for an identical fixture",
    )
    args = parser.parse_args()
    if (
        not 1 <= args.days <= 365
        or not 1 <= args.robots <= 1000
        or not 1 <= args.sites <= args.robots
        or not 1 <= args.missions <= 100000
        or not 1 <= args.interval <= 3600
    ):
        parser.error(
            "Use days 1..365, robots 1..1000, sites 1..robots, missions 1..100000, interval 1..3600"
        )
    if not args.namespace.replace("-", "").isalnum() or len(args.namespace) > 24:
        parser.error("namespace must be 1..24 alphanumeric/hyphen characters")
    print(
        json.dumps(
            seed(
                args.days,
                args.robots,
                args.sites,
                args.missions,
                args.interval,
                args.namespace,
                args.end,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
