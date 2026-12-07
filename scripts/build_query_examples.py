"""Record worked API requests and their representative measured query plans."""

import json
from pathlib import Path
from urllib.parse import urlencode

from fastapi.testclient import TestClient
from sqlalchemy.dialects.postgresql import dialect

from app.core.config import settings
from app.db import fleet  # noqa: F401
from app.db.commands import Base
from app.main import app

ROOT = Path("weekly/week-05")


def main():
    data = json.loads((ROOT / "results/query_plans.json").read_text(encoding="utf-8"))
    params = data["parameters"]
    times = {"start": params["start"], "end": params["end"], "limit": 2}
    robot = params["robot"]
    examples = [
        (
            "Raw telemetry",
            f"/v1/history/robots/{robot}/telemetry",
            times,
            "Telemetry history",
        ),
        (
            "Ten-second telemetry",
            f"/v1/history/robots/{robot}/telemetry",
            {**times, "resolution": "10s"},
            "Ten-second downsampling",
        ),
        (
            "One-minute telemetry",
            f"/v1/history/robots/{robot}/telemetry",
            {**times, "resolution": "1m"},
            "One-minute history",
        ),
        (
            "Missions at a site",
            "/v1/missions",
            {"site_id": params["site"], "start": params["start"], "limit": 2},
            "Site mission history",
        ),
        (
            "Mission status history",
            "/v1/missions",
            {"status": "CANCELLED", "start": params["start"], "limit": 2},
            "Mission status history",
        ),
        (
            "Robot assignment history",
            "/v1/assignments",
            {"robot_id": robot, "limit": 2},
            "Robot assignment history",
        ),
        (
            "Command history",
            f"/v1/history/robots/{robot}/commands",
            {"start": params["start"], "limit": 2},
            "Command history",
        ),
        (
            "Audit history",
            f"/v1/history/robots/{robot}/audit",
            {"start": params["start"], "limit": 2},
            "Audit history",
        ),
        (
            "Event history",
            f"/v1/history/robots/{robot}/events",
            {"start": params["start"], "limit": 2},
            "Event history",
        ),
        (
            "Ordered mission steps",
            f"/v1/missions/{params['mission']}",
            {},
            "Mission steps",
        ),
    ]
    settings.operator_tokens = {"examples": "synthetic-examples-token"}
    settings.fleet_store_enabled = False
    lines = [
        "# Week 5 worked query examples",
        "",
        "These requests ran against the seeded PostgreSQL fixture using the real FastAPI routes. Response cursors are shown as placeholders because they are signed and process-specific unless CURSOR_SECRET is configured.",
        "",
        "PowerShell curl examples use the development operator token in $env:OPERATOR_TOKEN. Replace the base URL if needed. All ranges are UTC and half-open [start,end). Bucket ranges must align to 10-second or minute boundaries.",
        "",
        "Each EXPLAIN is a representative SQL query for that endpoint's access pattern. The API adds authentication, policy bounds, limit+1 and cursor conditions. The benchmark keeps normal planner settings, warms each query three times and retains the median run. Before measurements remove query indexes in a transaction, including the step-order unique index, then roll back before after measurements. Never run this experiment on a shared database.",
        "",
        "The fixture contains generated data. Raw and event responses respect current retention even before physical deletion, so rerunning examples later can return fewer rows.",
        "",
    ]
    plans = {q["name"]: q for q in data["queries"]}
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer synthetic-examples-token"
        for index, (title, path, query, plan_name) in enumerate(examples, 1):
            response = client.get(path, params=query)
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, dict) and payload.get("next_cursor"):
                payload["next_cursor"] = "<opaque signed cursor>"
            url = (
                "http://127.0.0.1:8000"
                + path
                + ("?" + urlencode(query) if query else "")
            )
            plan = plans[plan_name]
            lines.extend(
                [
                    f"## {index}. {title}",
                    "",
                    "```powershell",
                    f'curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "{url}"',
                    "```",
                    "",
                    "Recorded response:",
                    "",
                    "```json",
                    json.dumps(payload, indent=2),
                    "```",
                    "",
                    "Representative SQL and bound parameters:",
                    "",
                    "```sql",
                    plan["sql"],
                    "```",
                    "",
                    "```json",
                    json.dumps(params, indent=2),
                    "```",
                    "",
                    "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:",
                    "",
                    "```json",
                    json.dumps(plan["before"], indent=2),
                    "```",
                    "",
                    "After:",
                    "",
                    "```json",
                    json.dumps(plan["after"], indent=2),
                    "```",
                    "",
                ]
            )
    lines.extend(
        [
            "## Cursor continuation",
            "",
            "Keep every original filter unchanged and pass next_cursor as cursor. The response shape remains {items, next_cursor}; null means there is no further page. Cursors bind to the resource, robot, time filters and resolution. A cursor cannot be reused for a different query.",
            "",
            "```powershell",
            "$first = Invoke-RestMethod -Headers @{Authorization=\"Bearer $env:OPERATOR_TOKEN\"} -Uri 'http://127.0.0.1:8000/v1/missions?limit=2'",
            "$cursor = [uri]::EscapeDataString($first.next_cursor)",
            '$next = Invoke-RestMethod -Headers @{Authorization="Bearer $env:OPERATOR_TOKEN"} -Uri "http://127.0.0.1:8000/v1/missions?limit=2&cursor=$cursor"',
            "```",
            "",
            "Keyset pagination avoids scanning an increasing OFFSET and uses an ID tie-breaker for identical timestamps. It provides stable continuation over existing rows, rather than a database snapshot across requests. Concurrent edits, new backdated arrivals and retention can change which rows remain visible.",
            "",
            "Legacy /v1/robots and /v1/robots/{id}/audit retain their older live/read contracts for compatibility. Every new Week 5 list uses the common envelope.",
            "",
        ]
    )
    (ROOT / "W05_Query_Examples.md").write_text("\n".join(lines), encoding="utf-8")
    schema = []
    for table in Base.metadata.sorted_tables:
        schema.append(
            {
                "name": table.name,
                "columns": [
                    {
                        "name": c.name,
                        "type": c.type.compile(dialect=dialect()),
                        "nullable": c.nullable,
                        "primary_key": c.primary_key,
                        "foreign_keys": [f.target_fullname for f in c.foreign_keys],
                    }
                    for c in table.columns
                ],
                "indexes": [
                    {
                        "name": i.name,
                        "columns": [c.name for c in i.columns],
                        "unique": i.unique,
                    }
                    for i in sorted(table.indexes, key=lambda x: x.name)
                ],
            }
        )
    (ROOT / "results/schema.json").write_text(
        json.dumps(schema, indent=2), encoding="utf-8"
    )
    print(
        f"Recorded {len(examples)} real API examples and {len(schema)} table definitions"
    )


if __name__ == "__main__":
    main()
