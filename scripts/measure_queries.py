"""Compare natural PostgreSQL plans in an isolated seeded database."""

import argparse
import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import text

from app.services.missions import store
from scripts.seed_fleet import uid


def run(output: Path) -> dict:
    store.ensure()
    with store.engine.connect() as connection:
        _start, _end = connection.execute(
            text(
                "SELECT min(captured_at),max(captured_at) FROM telemetry_samples WHERE robot_id='seed-robot-0000'"
            )
        ).one()
    params = {
        "robot": "seed-robot-0000",
        "site": "seed-site-0",
        "start": _end - timedelta(hours=6),
        "end": _end,
        "mission": uid("seed/mission/0"),
    }
    queries = [
        (
            "Telemetry history",
            "ix_telemetry_robot_time",
            "SELECT sample_id,captured_at,x,y,battery FROM telemetry_samples WHERE robot_id=:robot AND captured_at>=:start AND captured_at<:end ORDER BY captured_at,sample_id LIMIT 50",
        ),
        (
            "Ten-second downsampling",
            "ix_telemetry_robot_time",
            "SELECT date_bin(INTERVAL '10 seconds',captured_at,TIMESTAMPTZ '1970-01-01') bucket,count(*),avg(battery) FROM telemetry_samples WHERE robot_id=:robot AND captured_at>=:start AND captured_at<:end GROUP BY 1 ORDER BY 1 LIMIT 50",
        ),
        (
            "One-minute history",
            "ix_telemetry_robot_time and telemetry_rollups_pkey",
            """SELECT captured_at,sum(n) sample_count,sum(total)/sum(n) battery FROM (
            SELECT date_bin(INTERVAL '1 minute',captured_at,TIMESTAMPTZ '1970-01-01') captured_at,
            count(*) n,sum(battery) total FROM telemetry_samples WHERE robot_id=:robot
            AND captured_at>=:start AND captured_at<:end GROUP BY 1
            UNION ALL SELECT bucket_at,sample_count,battery_sum FROM telemetry_rollups
            WHERE robot_id=:robot AND bucket_at>=:start AND bucket_at<:end) combined
            GROUP BY captured_at ORDER BY captured_at LIMIT 50""",
        ),
        (
            "Global retention time range",
            "ix_telemetry_captured_brin",
            "SELECT count(*) FROM telemetry_samples WHERE captured_at>=:start AND captured_at<:end",
        ),
        (
            "Mission steps",
            "uq_mission_step_order",
            "SELECT * FROM mission_steps WHERE mission_id=:mission ORDER BY step_order",
        ),
        (
            "Site mission history",
            "ix_missions_site_time",
            "SELECT mission_id,status,created_at FROM missions WHERE site_id=:site AND created_at>=:start ORDER BY created_at,mission_id LIMIT 50",
        ),
        (
            "Mission status history",
            "ix_missions_status_time",
            "SELECT mission_id,created_at FROM missions WHERE status='CANCELLED' AND created_at>=:start ORDER BY created_at,mission_id LIMIT 50",
        ),
        (
            "Robot assignment history",
            "ix_assignments_robot_mission",
            "SELECT * FROM assignments WHERE robot_id=:robot LIMIT 50",
        ),
        (
            "Command history",
            "ix_command_robot_time",
            "SELECT command_id,state,issued_at FROM fleetlink_commands WHERE robot_id=:robot AND issued_at>=:start ORDER BY issued_at,command_id LIMIT 50",
        ),
        (
            "Audit history",
            "ix_audit_robot_time",
            "SELECT audit_id,at,action FROM fleetlink_audit WHERE robot_id=:robot AND at>=:start ORDER BY at,audit_id LIMIT 50",
        ),
        (
            "Event history",
            "ix_events_robot_time",
            "SELECT event_id,event_type,captured_at FROM events WHERE robot_id=:robot AND captured_at>=:start ORDER BY captured_at,event_id LIMIT 50",
        ),
        (
            "Expired command scan",
            "ix_fleetlink_commands_expires_at",
            "SELECT command_id FROM fleetlink_commands WHERE expires_at>=:start AND expires_at<:end",
        ),
        (
            "Pending command scan",
            "ix_fleetlink_commands_state",
            "SELECT command_id FROM fleetlink_commands WHERE state='QUEUED' LIMIT 50",
        ),
    ]

    def explain(connection, sql):
        # Warm each plan, then retain the median execution-time run, with full node/buffer evidence.
        runs = [
            connection.execute(
                text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql), params
            ).scalar_one()[0]
            for _ in range(3)
        ]
        return sorted(runs, key=lambda x: x["Execution Time"])[1]

    before = []
    indexes = []
    with store.engine.connect() as connection:
        brin_initial = explain(connection, queries[3][2])
        summarized = connection.execute(
            text(
                "SELECT brin_summarize_new_values('ix_telemetry_captured_brin'::regclass)"
            )
        ).scalar_one()
        connection.execute(text("ANALYZE"))
        connection.commit()
        transaction = connection.begin()
        try:
            indexes = list(
                connection.execute(
                    text(
                        """SELECT indexname,tablename FROM pg_indexes WHERE schemaname=current_schema()
               AND indexname LIKE 'ix_%' ORDER BY indexname"""
                    )
                ).mappings()
            )
            for row in indexes:
                connection.execute(text(f'DROP INDEX "{row["indexname"]}"'))
            connection.execute(
                text("ALTER TABLE mission_steps DROP CONSTRAINT uq_mission_step_order")
            )
            for _, _, sql in queries:
                before.append(explain(connection, sql))
        finally:
            # Restore every index and the uniqueness constraint before any after measurement.
            transaction.rollback()
        after = [explain(connection, sql) for _, _, sql in queries]
        counts = {
            table: connection.execute(
                text(f'SELECT count(*) FROM "{table}"')
            ).scalar_one()
            for table in (
                "robots",
                "sites",
                "missions",
                "mission_steps",
                "telemetry_samples",
                "events",
                "fleetlink_commands",
                "fleetlink_audit",
            )
        }
    data = {
        "brin_initial_plan": brin_initial,
        "brin_ranges_summarized": summarized,
        "database": "PostgreSQL 16",
        "method": "Median of three warmed EXPLAIN ANALYZE BUFFERS runs after ANALYZE and explicit BRIN range summarization. Before: query indexes and step-order constraint removed transactionally, then rolled back. Other integrity constraints retained. Planner settings unchanged. The initial BRIN plan is also retained so bulk-load maintenance effects remain visible.",
        "row_counts": counts,
        "parameters": {k: str(v) for k, v in params.items()},
        "queries": [],
    }
    for (name, index, sql), left, right in zip(queries, before, after):
        data["queries"].append(
            {
                "name": name,
                "index": index,
                "sql": sql,
                "before": left,
                "after": right,
                "speedup": round(
                    left["Execution Time"] / max(right["Execution Time"], 0.001), 2
                ),
            }
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2), encoding="utf-8")
    for row in data["queries"]:
        print(
            row["name"],
            row["before"]["Execution Time"],
            "ms ->",
            row["after"]["Execution Time"],
            "ms",
            flush=True,
        )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-index-experiment",
        action="store_true",
        help="Confirm this is an isolated database with no other application using it",
    )
    parser.add_argument(
        "--output", type=Path, default=Path("weekly/week-05/results/query_plans.json")
    )
    args = parser.parse_args()
    if not args.allow_index_experiment:
        parser.error(
            "Use an isolated seeded database and pass --allow-index-experiment"
        )
    run(args.output)


if __name__ == "__main__":
    main()
