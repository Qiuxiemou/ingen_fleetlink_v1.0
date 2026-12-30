# InGen FleetLink

[![FleetLink CI on main](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/actions/workflows/ci.yml?query=branch%3Amain+event%3Apush)

FleetLink lets an operator dispatch simulated rovers, track their missions and see when a position is too old to trust. The gateway records each command and its deadline. The simulator can refuse a late command even if the operator has lost contact.

[Capstone slides](docs/W08_Capstone_Deck.pdf) · [Watch the three-rover demo](weekly/week-08/W08_Demo_Recording.mp4) · [Release notes](weekly/week-08/RELEASE_NOTES.md) · [Decision records](docs/adr/README.md) · [Development guide](CONTRIBUTING.md)

## Run the full stack

Use a **fresh directory**, Git, Python 3.11+ on PATH as `python`, and a running Docker Engine with Linux containers and Compose v2 supporting `--wait`. Free loopback ports 15173, 18806, 18475 and 19090. The first build needs network access. Use a separate host or stop any previous FleetLink stack before running these five commands.

1. `git clone https://github.com/Qiuxiemou/ingen_fleetlink_v1.0.git` creates the project directory.
2. `cd ingen_fleetlink_v1.0` places you beside `docker-compose.yml`.
3. `python scripts/bootstrap.py` creates a private `.env.compose` and prints sign-in instructions. Running it again preserves existing values.
4. `docker compose --env-file .env.compose --profile metrics up -d --build --wait` starts PostgreSQL, the API, relay, simulator, console and Prometheus. Wait for Compose to finish.
5. `python scripts/check_stack.py --metrics` prints **Ready** after checking the database, operator access through the console, relay, metrics, scrape target and three increasing rover sample counters.

Open the [console](http://127.0.0.1:15173/) and enter `OPERATOR_TOKEN` from your own `.env.compose`. Keep that file off screen and out of Git. Select Rover-0001, choose **Acquire control** and send **STOP**. The trail should end in **SUCCEEDED**. The rovers start in safe hold. See [the impairment walkthrough](weekly/week-08/README.md) for a delayed command and recovery.

For a lighter launch omit both `--profile metrics` and the check's `--metrics`. Stop the full stack with `docker compose --env-file .env.compose --profile metrics down`. Keep the environment file with the named database and journal volumes. If readiness fails, inspect `docker compose --env-file .env.compose --profile metrics ps` and [the recovery runbook](weekly/week-07/W07_Observability.md) before changing credentials.

## Architecture

```mermaid
flowchart LR
    Browser["React console"] <-->|"REST and console stream"| Edge["nginx :15173"]
    Edge <--> API["FastAPI and WebSocket gateway :18806"]
    Rovers["Python rovers and SQLite journals"] <-->|"JSON WebSocket"| Proxy["Toxiproxy"]
    Proxy <-->|"/v1/link"| API
    Java["Java reference client"] <-->|"/v1/link"| API
    API <-->|"Leases, audit, missions and history"| DB[("PostgreSQL 16")]
    Prom["Prometheus :19090"] -->|"/metrics"| API
```

One gateway worker owns the live registry, operator presence and console stream. PostgreSQL owns durable command and mission records. The relay's control API listens on 18475. Only the simulated rover link passes through it, so the console can report a robot outage. The Java reference client runs separately.

## REST and link protocol

See [interactive REST documentation](http://127.0.0.1:18806/docs), [OpenAPI JSON](http://127.0.0.1:18806/openapi.json), [v1 frames](docs/W02_Protocol_Spec.md), [resumption](docs/W03_Resilience_Design.md) and [command extensions](weekly/week-04/W04_Command_Semantics.md). Release 1.0.0 keeps the `/v1` wire contract. On the host use `http://127.0.0.1:18806` for HTTP and `ws://127.0.0.1:18806` for WebSocket. Operator HTTP requests use `Authorization: Bearer <operator-token>`. The console handles presence and authentication.

| Purpose | Interface |
| --- | --- |
| Process, database, counters | GET `/healthz`, `/readyz`, `/metrics`. An unavailable database yields 503 on readiness. |
| Current data | GET `/v1/robots`, `/v1/robots/{id}`, `/v1/robots/{id}/telemetry/latest` or `/v1/robots/{id}/events/latest` |
| Control | POST or DELETE `/v1/robots/{id}/lease`, POST `/v1/robots/{id}/commands`, GET `/v1/robots/{id}/commands/{command_id}` or `/v1/robots/{id}/audit` |
| Planning | GET or POST `/v1/missions`, GET or PATCH `/v1/missions/{id}`, POST `/v1/missions/{id}/assign` or `/v1/missions/auto-assign`, GET `/v1/assignments` |
| Configuration and history | List sites, zones, waypoints and fleet robots under `/v1`. GET `/v1/history/robots/{id}/telemetry`, PUT `/v1/retention/policies/{platform}`. See [worked requests](weekly/week-05/W05_Query_Examples.md). |
| Alerts | GET or POST `/v1/rules`, GET `/v1/events`, POST `/v1/events/{id}/acknowledge` |
| Robot stream | `/v1/link` authenticates HELLO, negotiates capabilities with WELCOME, then carries heartbeat, telemetry and command frames. Each connection resets its frame sequence. The telemetry sample sequence survives resumption. |
| Operator streams | `/v1/console` delivers scoped snapshots. Standalone control clients maintain `/v1/operators/presence` and ping more frequently than every ten seconds. |

## Command behaviour

The operator needs live presence and the exclusive lease for that robot. An accepted command starts in `QUEUED`. The gateway writes `SENT` before transmission. Acknowledgements can advance it through `ACKED` and `EXECUTING`. Outcomes are `SUCCEEDED`, `FAILED`, `CANCELLED` or `EXPIRED`. Check the audit history for late replies.

- A retry keeps the original ID and deadline. The gateway retries unacknowledged commands every 500 ms while valid. Reusing the same operator, robot, key and payload returns the same record. A changed payload returns 409. The simulator journals the ID before starting an action.
- A valid STOP preempts movement on arrival. Network delay can still make it late. The robot checks the deadline and lease before acting. Motion also requires clock uncertainty at most 100 ms and an absolute offset at most two seconds.
- Losing operator presence cancels active commands. Losing heartbeat acknowledgements for 2.5 seconds triggers local safe hold. A fresh command requires a valid lease. A risk prediction has no control authority.

## Configuration

| Setting | Where it applies |
| --- | --- |
| `PG_PASSWORD` | Bootstrap generates the local PostgreSQL password. Compose constructs `DATABASE_URL` for the API. The database has no host port. |
| `ROBOT_DEV_TOKEN` | Shared development credential for the simulator and gateway. |
| `OPERATOR_TOKEN` | Bootstrap generates the local reviewer token. Compose maps it into the API's `OPERATOR_TOKENS` JSON object. |
| `CURSOR_SECRET` | Signs history cursors. Keep it stable between restarts. |
| `LINK_PREDICTOR_ENABLED` | Defaults to false in the application. Bootstrap enables it in the demonstration. |
| `FLEET_STORE_ENABLED`, `LAB_PROBES` | Application defaults are true and false respectively. Use probes only in the isolated lab. |
| `BATCH_INGEST`, `SCHEDULER_PREFILTER`, `PARALLEL_LEASES`, `HEARTBEAT_READ_AHEAD` | Application switches default to true. The benchmark harness varies these for comparisons. |

[Application settings](app/core/config.py) also accept variables from a local `.env`. Compose passes only the variables mapped in [its service definitions](docker-compose.yml). Edit [the scenario](simulator/compose.yaml) for counts, sampling frequency and waypoints. Restore its defaults for the three-rover check.

## What the measurements show

The [report and reproduction steps](weekly/week-07/README.md) describe the Windows host with 16 logical CPUs, 31.3 GiB RAM, Python 3.11.18, one gateway process and PostgreSQL 16. Each row below describes a different experiment.

| Experiment | Finding |
| --- | --- |
| [Virtual patrols](weekly/week-07/results/qoe.csv) across 45 configurations and 4,500 fleet trials | With no retries, all laps completed at 50 ms one way and none at 100 ms. At zero added latency with a 5% modeled retry probability, 10–12% finished. The model simulates retry costs, not individual TCP packets. |
| [Wall-clock command sweep](weekly/week-07/results/budget.csv) across 14 profiles | Clean STOP acknowledgement p95 was 3.58 ms across 25 probes. Of 269 command checks, 152 expired. No command started late or ran twice. |
| [Load test](weekly/week-07/results/capacity.csv) with 250 attempted rover connections at 5 Hz and three observers | Across roughly 15 seconds per run, the serial writer sustained 10.92 rows/s and the batched writer 1,241.47 rows/s. The serial run lost connections. Fan-out p95 fell from 7,406 to 304 ms. |
| [Held-out simulated windows](weekly/week-07/W07_Link_Predictor.md) | The forest scored 0.5275 F1 against the threshold rule's 0.0406. Recall was 46.84%. The median first warning preceded the gateway's OFFLINE declaration by 3.60 s. |

## Limits and handoff

- Use this stack on a trusted local machine with synthetic data. It uses development credentials and plaintext local connections. No physical robot or field network was tested.
- A gateway restart loses live sessions. Robots must reconnect. A 300-sample buffer covers about 60 seconds at 5 Hz. Longer interruptions can discard older samples.
- **250 passive connections do not establish mission capacity.** At 25 concurrent patrols, two direct runs finished 23 and 24 laps. The proxy runs finished 0 and 17. Repeat under controlled load before setting a service target.
- Schedule [retention cleanup](weekly/week-05/README.md) separately. The stack enforces history windows on reads but does not schedule the deletion job.
- Next experiments should compare transports under jitter, test shared session ownership across workers and validate local fallback behaviour with field data. See the [release checklist](weekly/week-08/README.md).

## Weekly submissions

| Week | Deliverables |
| --- | --- |
| [Week 1](weekly/week-01/README.md) | Service foundation, architecture decisions, failure modes, and readiness checks |
| [Week 2](weekly/week-02/README.md) | Protocol v1, robot REST API, simulator v0, and contract tests |
| [Week 3](weekly/week-03/README.md) | Network lab, liveness, session recovery, telemetry replay, and measured link budget |
| [Week 4](weekly/week-04/README.md) | Durable commands, expiry, deduplication, exclusive leases, audit, Fari events, and Java reference |
| [Week 5](weekly/week-05/README.md) | Alembic schema, missions and assignment queue, history queries, retention, and measured indexes |
| [Week 6](weekly/week-06/README.md) | React operator console, WebSocket delivery, alerts, browser acceptance and demo |
| [Week 7](weekly/week-07/README.md) | Reproducible patrol trials, link risk predictor, measured capacity and deployment |
| [Week 8](weekly/week-08/README.md) | Release notes, decision archive, capstone slides, live test, recording and scan results |

The implementation continues under app/, console/ and simulator/. Each weekly index links its documents, tests, and runnable tools.

## Local development

See [CONTRIBUTING.md](CONTRIBUTING.md) for isolated setup, migrations, development credentials, and test commands.

## Verification

The [test database and verification steps](CONTRIBUTING.md#verification) also support the weekly experiments. See the [release checks](weekly/week-08/README.md#release-checks) for coverage and the Gitleaks scan.

## Source material

This repository uses synthetic scenarios, waypoints and telemetry. Keep internal documents, credentials and personal review material outside the public tree. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for attribution.
