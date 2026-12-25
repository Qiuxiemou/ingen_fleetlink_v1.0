# FleetLink operator runbook

Use the [local deployment instructions](../../README.md#run-the-full-stack). This is a development stack with one gateway worker. Keep diagnostics on loopback. The scrape endpoint has no authentication. Never include tokens, raw headers or the local environment file in a report.

## First checks

1. Check [process health](http://127.0.0.1:18806/healthz) and [database readiness](http://127.0.0.1:18806/readyz). Run `docker compose --env-file .env.compose --profile metrics ps`.
2. Inspect [raw counters](http://127.0.0.1:18806/metrics) or [Prometheus](http://127.0.0.1:19090/targets). Verify the scrape target is up before interpreting a flat chart. Counters reset with the worker.
3. Get recent gateway logs with `docker compose --env-file .env.compose logs --since 5m api`. Match an HTTP response's `X-Request-ID` with `correlation_id` in JSON logs. A valid UUID supplied by the client is preserved. Each robot socket gets its own `connection_id` and correlation context. Use robot ID and UTC time to follow a reconnect across sockets. Metric labels omit robot and operator IDs.

## Common incidents

| Incident | What the operator sees | Evidence to check | First action and recovery |
| --- | --- | --- | --- |
| Gateway saturation | Several live robots show old poses, console updates slow down and heartbeat delays rise together. | Compare loop delay and fan-out p95 against their preceding five-minute baselines. Check inbound rate, CPU and resident memory with `docker stats --no-stream`. | Pause new simulated fleets and nonessential viewers. Keep safety limits in force. Confirm delays fall and fresh poses arrive before adding load in small groups. Use one gateway worker while sessions are in memory. |
| PostgreSQL unavailable | Readiness fails even if the process is alive. Writes stall and command outcomes may be unknown. | Look for a failing `/readyz`, transaction errors and a drop in successful DB observations. Check `docker compose --env-file .env.compose exec -T db pg_isready -U fleetlink`. | Stop new assignments. Inspect database health, storage and connectivity. Restore availability with the original database volume and credentials. After readiness recovers, reconcile outstanding IDs and audit records before retrying anything. |
| Reconnect storm after outage | OFFLINE count surges, then many robots reconnect and replay old telemetry. | Watch new and resumed handshakes, OFFLINE count, heartbeat RTT and batch size together. Compare latest sample sequence with capture age. | Verify the network path has recovered and end intentional lab impairment. Leave client backoff enabled, stagger any required restarts and hold new assignments. Resume only after replay drains, telemetry is current and lease ownership is confirmed. |

## Prometheus queries

The first two histogram queries separate scheduling delay from server-side snapshot delivery. The database histogram records successful cursor time. An unavailable database can stop contributing samples. The load experiment also measures delivery through WebSocket decode on the receiving client.

```promql
fleetlink_robots
sum by (kind) (rate(fleetlink_handshakes_total[2m]))
sum by (type) (rate(fleetlink_messages_total[2m]))
sum by (state) (increase(fleetlink_command_outcomes_total[5m]))
increase(fleetlink_assignment_conflicts_total[5m])
histogram_quantile(0.95, sum by (le) (rate(fleetlink_loop_delay_seconds_bucket[2m])))
histogram_quantile(0.95, sum by (le) (rate(fleetlink_fanout_seconds_bucket[2m])))
histogram_quantile(0.95, sum by (le) (rate(fleetlink_heartbeat_rtt_seconds_bucket[2m])))
histogram_quantile(0.95, sum by (le) (rate(fleetlink_db_seconds_bucket[2m])))
histogram_quantile(0.95, sum by (le) (rate(fleetlink_ingest_batch_size_bucket[2m])))
```

## Confirm recovery

On the default three-rover stack run `python scripts/check_stack.py --metrics`. Omit the switch when running without Prometheus. Confirm three advancing sequences, a ready API and a healthy scrape. Recheck terminal outcomes by command ID. A link-risk warning is advisory. Keep controls disabled whenever the normal connection, freshness or lease checks fail.

[Metric definitions](../../app/core/metrics.py) · [Prometheus configuration](../../deployment/prometheus.yml) · [Smoke check](../../scripts/check_stack.py)
