# Week 5 submission

- [Data model](W05_Data_Model.docx) and [GitHub-readable model](W05_Data_Model.md)
- [Worked query examples](W05_Query_Examples.md), including curl, recorded responses and before/after EXPLAIN ANALYZE
- [Verification report](W05_Test_Report.md)
- [Raw query plans](results/query_plans.json), [seed fixture](results/seed_dataset.json), [simulator acceptance](results/mission_acceptance.json) and [pytest output](results/pytest.txt)
- [Engineering log](../Wk-05-Log.md)
- [Database models](../../app/db/fleet.py), [migrations](../../migrations/versions), [mission service](../../app/services/missions.py), [history service](../../app/services/history.py) and [tests](../../tests/test_mission_store.py)

## Run the service

Use Python 3.11, uv, Docker Desktop and PostgreSQL 16. Install with `uv sync --locked`. Start a disposable database, or use a private existing development database:

```powershell
docker run --rm -d --name fleetlink-w05-dev -p 127.0.0.1:55435:5432 -e POSTGRES_USER=fleetlink -e POSTGRES_PASSWORD=change_me -e POSTGRES_DB=fleetlink postgres:16
$env:DATABASE_URL='postgresql+psycopg://fleetlink:change_me@127.0.0.1:55435/fleetlink'
uv run alembic upgrade head
uv run alembic check
```

Generate separate development robot/operator tokens and a cursor secret using `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"`. Configure DATABASE_URL, ROBOT_DEV_TOKEN, OPERATOR_TOKENS (for example `{"alice":"your-operator-token"}`), FLEET_STORE_ENABLED=true and CURSOR_SECRET in the private .env. A stable CURSOR_SECRET preserves cursors across restarts; leaving it empty uses a process-local random secret.

```powershell
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 32768
```

Run `uv run python -m simulator.run simulator/scenario.yaml` in a second terminal with the same .env. In a third terminal, use the operator token and provision a synthetic site:

```powershell
$env:OPERATOR_TOKEN='your-operator-token'
$headers=@{Authorization="Bearer $env:OPERATOR_TOKEN"}
$base='http://127.0.0.1:8000/v1'
Invoke-RestMethod -Method Put -Uri "$base/sites/demo" -Headers $headers -ContentType application/json -Body '{"name":"Synthetic site"}'
Invoke-RestMethod -Method Put -Uri "$base/zones/demo" -Headers $headers -ContentType application/json -Body '{"name":"Patrol area","site_id":"demo"}'
Invoke-RestMethod -Method Put -Uri "$base/waypoints/demo-a" -Headers $headers -ContentType application/json -Body '{"zone_id":"demo","x":0,"y":0}'
Invoke-RestMethod -Method Put -Uri "$base/waypoints/demo-b" -Headers $headers -ContentType application/json -Body '{"zone_id":"demo","x":2,"y":0}'
Invoke-RestMethod -Method Put -Uri "$base/fleet/robots/sim-0001" -Headers $headers -ContentType application/json -Body '{"site_id":"demo","zone_ids":["demo"]}'
$mission=Invoke-RestMethod -Method Post -Uri "$base/missions" -Headers $headers -ContentType application/json -Body '{"name":"Two-waypoint patrol","site_id":"demo","kind":"ONESHOT","steps":[{"waypoint_id":"demo-a"},{"waypoint_id":"demo-b"}]}'
$queued=Invoke-RestMethod -Method Post -Uri "$base/missions/$($mission.mission_id)/queue" -Headers $headers -ContentType application/json -Body (@{version=$mission.version}|ConvertTo-Json)
Invoke-RestMethod -Uri "$base/missions/$($mission.mission_id)" -Headers $headers
```

The worker claims compatible queued missions about once per second. For explicit manual assignment use POST /v1/missions/{id}/assign with robot_id and version. A robot requires a fresh link observation, sufficient battery, motion capabilities and every zone grant. It must have no existing ACTIVE/PAUSED assignment or operator lease. ONESHOT ends after its final confirmed result; PATROL loops until paused, cancelled or failed.

POST /v1/missions/{id}/pause, /resume and /cancel require the latest version. PATCH /v1/missions/{id} accepts version, name and min_battery for DRAFT/QUEUED edits. Stale writes return 409. Resume can return OUTCOME_PENDING until the robot reports the interrupted command. Use GET before each action to obtain the current version.

## History and retention

Every new list returns `{items, next_cursor}` with limit 1..200. Preserve the original filters when continuing with cursor. Telemetry history is GET /v1/history/robots/{id}/telemetry with aware UTC start/end and resolution raw, 10s or 1m. Align aggregate bounds to the selected bucket. Mission history supports site_id, robot_id, status, start and end. Command, audit and event histories use /v1/history/robots/{id}/{resource}. All history endpoints require operator authentication. Legacy live robot and audit endpoints retain their earlier response shapes.

Rover raw telemetry/events default to 7 days and minute aggregates to 90 days; Fari uses 1 and 7 days. PUT /v1/retention/policies/{platform} changes raw_days and rollup_days. Reads immediately apply these limits. Dry-run performs calculations in a rolled-back transaction; apply mode commits aggregation and deletion atomically:

```powershell
uv run python -m scripts.retention
uv run python -m scripts.retention --apply
```

Schedule the apply command regularly with cron or the host's scheduler, using this working directory and private environment. For example, an hourly cron entry can invoke `uv run python -m scripts.retention --apply` after changing to the repository directory. Scheduling is an explicit deployment step; API age filtering does not reclaim disk space. Audit and command targets have separate retention from telemetry.

## Seed and reproduce measurements

Use an isolated database for seeds and index experiments. The fixed fixture is synthetic and samples Rover history every 60 seconds to keep its size bounded; Fari creates no pose rows. Live simulator sampling stays at its configured rate. Keep namespace and --end unchanged for an identical rerun; use a new namespace or fresh database for a different fixture.

```powershell
uv run python -m scripts.seed_fleet --days 14 --robots 30 --sites 3 --missions 3000 --interval 60 --end 2026-12-07
uv run python -m scripts.measure_queries --allow-index-experiment
uv run python -m scripts.build_query_examples
uv run --group report python -m scripts.build_week5_documents
```

The plan experiment removes non-constraint query indexes and the step-order uniqueness constraint in a transaction, records before plans, rolls back, then records after plans with normal planner settings. It must have exclusive use of its isolated database. It leaves all indexes restored. Results are warm database execution times, not HTTP latency or production capacity.

## Verification

Set FLEETLINK_TEST_DATABASE_URL to an isolated PostgreSQL URL, then run these sequentially:

```powershell
uv run ruff check .
uv run black --check .
uv run mypy app simulator
uv run pytest -q --cov=app --cov=simulator --cov-report=term-missing
uv run python -m scripts.verify_missions
```

Mission tests create private schemas and remove only those owned fixtures. The assignment test repeats eight independent assigners 200 times; the queue test uses competing SKIP LOCKED workers. Tests cover migrations/adoption, actual result-driven progress, pause/resume, stale versions, capability/battery/site/zone gates, cursor binding, retention dry-run, policy differences, weighted rollups and replay deduplication. The simulator check completes two real waypoint commands and verifies mission/history survival after restarting its temporary gateway.

Run one application worker. Row locks and uniqueness constraints protect concurrent database clients; distributed WebSocket routing and production operator roles remain outside this phase.
