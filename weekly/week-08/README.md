# Week 8 · FleetLink 1.0.0

[Ten-slide capstone PDF](../../docs/W08_Capstone_Deck.pdf) · [42-second screen recording](W08_Demo_Recording.mp4) · [Recorded checks](demo.json) · [Engineering log](../Wk-08-Log.md) · [Release notes](RELEASE_NOTES.md)

This release brings the existing gateway, simulated fleet, console and experiment tools together. It updates the package and OpenAPI version to 1.0.0 and retains the v1 wire protocol. Start with the [five-command quickstart](../../README.md#run-the-full-stack). The [architecture archive](../../docs/adr/README.md) preserves four design milestones and the changes that followed.

## Reproduce the demonstration

Use **only a disposable local Compose stack**. The exercise controls the shared simulator relay and disconnects all three simulated rovers for about five seconds. It sends two STOP requests as the local reviewer. Close any existing reviewer tab first. The client refuses an already disabled relay, existing impairments, an unexpected upstream or a different fleet.

With Node.js 22, run the following from the project root after the stack passes its health check. The first two commands install the locked console dependencies and Chromium. The demonstration reads the local credentials directly. Share only the browser window.

```sh
npm --prefix console ci
npm --prefix console exec -- playwright install chromium
node console/record-release.cjs --disposable-stack --live
python scripts/check_stack.py --metrics
```

Omit `--live` to record without a visible window. The script adds an explanatory footer to the browser. The console, command statuses and positions come from the running stack. Local video, screenshots and an event log go under `console/.recordings/release/`. The published MP4 omits the first second of sign-in. Event times in the JSON file start at browser capture.

| Approximate point in the video | What to look for |
| --- | --- |
| 00:00–00:09 | All three rovers report ONLINE. The reviewer acquires control of Rover-0001. The first STOP succeeds. |
| 00:09–00:20 | Toxiproxy adds 300 ms each way. The next STOP has a 100 ms lifetime and ends in EXPIRED. |
| 00:20–00:25 | Repeated slow heartbeats produce DEGRADED. |
| 00:25–00:30 | The relay closes. All rovers report OFFLINE and the command button becomes unavailable. |
| 00:30–00:42 | Sessions resume. The script verifies the original IDs, higher resumption and sample counters and fresh data. The recorded replay counts were 33, 29 and 32. Counts vary with timing. |

The script removes its two latency settings and re-enables the relay in cleanup. If the process is forcibly interrupted, recreate the relay in **this disposable project only** with `docker compose --env-file .env.compose --profile metrics up -d --no-deps --force-recreate proxy`. Wait for backoff and replay, then rerun the health check. Do not delete the database or journal volumes.

## Release checks

Local checks on 30 December 2026 used Windows, Python 3.11.18, an isolated PostgreSQL 16 test database and Linux containers on Docker Desktop.

| Check | Result |
| --- | --- |
| Lock file, Ruff, Black and mypy | Passed. Mypy checked 36 application and simulator files. Black checked Python files only. |
| pytest with PostgreSQL | 79 passed, 86% statement coverage across `app` and `simulator` |
| TypeScript, Vite and Vitest | Production build passed. Six component tests passed. |
| Full deployment | The API, console proxy, database, reviewer authentication, relay, advancing sequences and Prometheus target passed before and after the demonstration. |
| Gitleaks 8.28.0 | Passed with the reviewed fixture exception described below. |
| Hosted CI | [Runs by commit](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/actions/workflows/ci.yml) and [main branch results](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/actions/workflows/ci.yml?query=branch%3Amain+event%3Apush) |

### Local acceptance on the release code

The [local results](acceptance.json) come from a clean local clone of the release code. They are separate from the Week 7 performance study and GitHub Actions. The follow-up commit adds documentation and this evidence only.

- The Alembic check found no pending schema changes. The mission test completed two steps and retained its history across a gateway restart.
- Chromium observed the stale warning and disabled controls after 2,379 ms in the console test. The Java 17 client executed one STOP when the same request was submitted twice.
- The [recovery test](../../scripts/verify_recovery.py) isolated a failed login to one rover. The [15-second blackout probe](../../scripts/measure_links.py) detected the outage after 1.515 s and restored the same session 1.062 s after the link returned.
- The [command test](../../scripts/verify_commands.py) covered a clean connection, 300 ms latency, 10% loss and a 15-second blackout. Of 77 commands, 40 expired. None started late or executed twice. These four cases follow the [CI procedure](../../.github/workflows/ci.yml). Use the [test database setup](../../CONTRIBUTING.md#verification) on an isolated host.

### Scan scope

The initial scan flagged 402 `idempotency_key` values. The [command test](../../scripts/verify_commands.py) generated 401 version 4 UUIDs in the archived Week 4 result. The [seed script](../../scripts/seed_fleet.py) supplied one version 5 UUID in the Week 5 query examples. These identify repeated synthetic requests. They grant no access. [The scan configuration](../../.gitleaks.toml) keeps the default rules and limits the generic API key exception to complete UUID lines with that field name in those two paths.

Repeat on a full clone with all relevant refs fetched. Run the first command at the repository root. For the second, unpack a Git archive into an empty directory and change into its root so the scanner sees the exact repository-relative paths. Keep reports outside the checkout. The history check covers locally available refs. It cannot assess unreachable objects or independent copies.

```sh
gitleaks git . --log-opts="--all" --redact
gitleaks dir . --redact
```

## Evidence for the review

- [Command rules and reconciliation](../week-04/W04_Command_Semantics.md) and [measured command results](../week-07/results/budget.csv)
- [Database model](../week-05/W05_Data_Model.md), [worked queries](../week-05/W05_Query_Examples.md) and [concurrency checks](../week-05/W05_Test_Report.md)
- [Console acceptance](../week-06/README.md) and [deployment incident procedures](../week-07/W07_Observability.md)
- [Performance report, raw runs and reproduction instructions](../week-07/README.md) and [predictor limits](../week-07/W07_Link_Predictor.md)
- [Contribution guide](../../CONTRIBUTING.md), [MIT license](../../LICENSE) and [third-party notices](../../NOTICE)

The tag and release should point to the same reviewed commit that contains this recording and deck. Check both hosted jobs on that main commit before publishing.
