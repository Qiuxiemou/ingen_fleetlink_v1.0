# InGen FleetLink v1.0.0

FleetLink connects three simulated rovers to a live operator console. The included demonstration shows a successful STOP, an expired command under delay and automatic recovery after a shared network outage.

## What ships

- A versioned JSON WebSocket protocol, FastAPI gateway, Python simulator and Java 17 STOP reference client.
- A network lab with heartbeat monitoring, bounded replay, session resumption and local safe hold.
- Expiring commands with durable identities, exclusive control leases and an audit trail.
- PostgreSQL missions, concurrent assignment checks, paginated history and retention tools.
- A React console with stale-position warnings, alerts and an optional link risk indicator.
- A repeatable patrol study, telemetry load tests, Prometheus metrics and a local Compose deployment.

## Verification and compatibility

The local release check passed 79 Python tests with 86% statement coverage, six console tests and the three-rover deployment check. Gitleaks passed with a narrowly scoped exception for synthetic request identifiers. In the prior 14-profile command sweep, 152 of 269 commands expired and none started late or executed twice.

The package and OpenAPI metadata now report 1.0.0. The REST and WebSocket contracts remain v1. No schema changes were added during release preparation. Keep the existing credentials, database and journals together when updating an existing lab.

Use the stack for simulated workloads on a trusted host. One gateway owns live sessions. The 250-client telemetry test does not establish concurrent mission capacity. The predictor was evaluated on simulated traces and remains advisory.

[Getting started](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/blob/v1.0.0/README.md) · [Slides](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/blob/v1.0.0/docs/W08_Capstone_Deck.pdf) · [Demo and verification](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/tree/v1.0.0/weekly/week-08) · [Architecture decisions](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/tree/v1.0.0/docs/adr)
