# 0002 · Store missions and bounded history in PostgreSQL

[Decision index](README.md) · [Full original record](01-architecture.md)

## Week 1, ADR 2 · Storage

> Use PostgreSQL for mission and assignment transactions and for bounded telemetry retention. At 6 telemetry rows/s per robot, 20 robots produce 120 rows/s, or 10.368 million rows per continuous day. Budgeting 320 B per row for a compact record plus one index yields 3.32 GB/day or 23.22 GB in seven days. At 8 active hours per day, that becomes 1.11 GB/day or 7.74 GB in seven days. These decimal GB estimates exclude WAL, replicas, backups, and bloat. One sustained hour at the 21 Hz burst rate would add 1.08 million rows over baseline, about 346 MB.
>
> Model missions, robots, and assignments with foreign keys and an explicit constraint on the active assignment. Use row locking for claims and consider `SKIP LOCKED` when several workers compete for queued work. MySQL also supports relational constraints and row locking. PostgreSQL gives the design declarative time partitioning as an option for retention and straightforward measurement of query plans. MongoDB can model time-series data, but the assignment invariant spans several related records. Measure actual bytes per row and query latency before committing to a retention period or partition scheme.

## Implementation through v1.0.0

The [Week 5 record](04-missions.md) documents the measured B-tree and BRIN indexes and defers partitioning. Two partial unique indexes protect active and paused work. Week 7 [batched telemetry](../../app/services/ingestion.py). Its [5 Hz benchmark](../../weekly/week-07/results/capacity.csv) used different sampling conditions from the Week 1 sizing estimate.

[PostgreSQL tests](../../tests/test_mission_store.py) and [query measurement](../../scripts/measure_queries.py).
