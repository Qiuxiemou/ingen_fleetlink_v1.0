# Week 6 operator console

[Watch or download the 82-second demonstration](W06_Demo_Recording.mp4) and read the [operator experience notes](W06_Operator_UX_Notes.docx). The [engineering log](../Wk-06-Log.md) explains the freshness decision.

## Run and inspect

- [Console setup, API examples and reproducible browser test](../../console/README.md)
- [React application](../../console/main.tsx), [site map](../../console/map.tsx), [control and alert panels](../../console/panels.tsx)
- [Console WebSocket and event endpoints](../../app/api/console.py), [rule evaluation](../../app/services/alerts.py), [Alembic revision 004](../../migrations/versions/004_console_alerts.py)
- [Browser harness](../../scripts/verify_console.py), [Playwright scenario](../../console/smoke.spec.ts), [component tests](../../console/panels.test.tsx) and [PostgreSQL tests](../../tests/test_mission_store.py)

## Recorded local checks

| Check | Result |
| --- | --- |
| Python application and simulator | [70 tests passed, 85% line coverage](results/pytest.txt) |
| React components | 5 tests passed covering badge text, timer, replay, expiry, connection, lease and motion confirmation |
| Chromium | Three robots, patrol, lease, successful STOP, delayed command expiry, acknowledgement, isolated blackout and recovery passed |
| Browser delivery | [1,085 online samples, median 102 ms, p95 171 ms](results/fanout.json) |
| Blackout | Stale indication and disabled sending after 2.426 seconds, within the three-second target |
| Slow observer | No second frame before acknowledgement. A 2.3-second pause skipped 15 superseded frames |
| Build and schema | TypeScript, Vite build, Ruff, Black, mypy and Alembic consistency checks passed |

The recorder uses a live local TCP relay on Rover-0001. It adds 450 ms in each direction, then restores normal traffic before a separate blackout. A 150 ms TTL exercises expiry. The remaining robots use direct connections. The same-host measurement subtracts gateway telemetry receipt time from the Playwright frame notification time for each distinct online robot sample. It includes observer overhead and excludes screen painting. It is a local delivery measurement, not an ingestion capacity or long-running memory benchmark.

The dashboard is a bounded live view. The slow observer test checks the one-frame credit protocol while a separate operator continues receiving updates. Retained history is accessible through the cursor APIs. The backend supports one gateway process. Run the test harness against a separate development database, with no real robots or private site data.
