# Week 5 verification report

67 passed in 44.10s

Application and simulator line coverage: 84% in the recorded local run. Ruff, Black and mypy pass. PostgreSQL tests use owned temporary schemas.

## Concurrency and correctness

- Two hundred rounds, eight independent assigners per round: exactly one winner in every round.
- Competing SKIP LOCKED workers assign eight different robots to eight different missions.
- Concurrent manual edits with one starting version produce one successful edit.
- Mission progress changes only on robot-confirmed results, with duplicate and reconnect result protection.
- Upgrade/adoption preserves a real legacy command after recreating migration bookkeeping.
- Dry-run, repeat cleanup, platform retention, API age bounds, duplicate ingestion and weighted aggregation pass.

## Actual simulator acceptance

```json
{
  "mission_id": "7c4b71eb-8d28-4037-873c-d38ece359572",
  "robot_id": "w05-023526b0-0001",
  "status": "SUCCEEDED",
  "completed_steps": 2,
  "robot_completed_commands": 2,
  "history_samples_before_restart": 40,
  "history_survived_restart": true,
  "queue_assignment": true,
  "latest_mode": "STOPPED"
}
```

The acceptance script creates and queues a two-waypoint mission through HTTP, waits for automatic assignment and real robot results, then restarts the gateway and reads the same persisted mission/history.

## Query plans

Fixed fixture: 14 days, 30 robots, 3 sites, 3,000 missions, 12,000 steps and 544,320 Rover samples. No Fari location samples are seeded.

Median of three warmed EXPLAIN ANALYZE BUFFERS runs after ANALYZE and explicit BRIN range summarization. Before: query indexes and step-order constraint removed transactionally, then rolled back. Other integrity constraints retained. Planner settings unchanged. The initial BRIN plan is also retained so bulk-load maintenance effects remain visible.

| Query | Before ms | After ms |
| --- | ---: | ---: |
| Telemetry history | 10.786 | 0.064 |
| Ten-second downsampling | 11.332 | 0.332 |
| One-minute history | 10.581 | 0.495 |
| Global retention time range | 20.507 | 1.487 |
| Mission steps | 0.645 | 0.023 |
| Site mission history | 0.415 | 0.048 |
| Mission status history | 0.333 | 0.024 |
| Robot assignment history | 0.119 | 0.059 |
| Command history | 0.124 | 0.022 |
| Audit history | 0.201 | 0.027 |
| Event history | 0.193 | 0.035 |
| Expired command scan | 0.464 | 0.019 |
| Pending command scan | 0.574 | 0.034 |

An early bulk-load run, before BRIN maintenance, took 46.484 ms with the index versus 23.331 ms without query indexes and rechecked 529,096 nonmatching rows. That result led to explicit range summarization in the seed and measurement scripts. The recorded final plans above use maintained summaries. See [initial observation](results/brin_bulk_load_observation.json).

These measurements describe this bounded synthetic fixture and warmed SQL execution, rather than HTTP latency or production capacity. Cleanup must be scheduled in deployment; API filtering applies retention immediately. Runtime WebSocket routing still uses one worker.

Evidence: [pytest output](results/pytest.txt), [full query plans](results/query_plans.json), [worked queries](W05_Query_Examples.md), [seed description](results/seed_dataset.json).
