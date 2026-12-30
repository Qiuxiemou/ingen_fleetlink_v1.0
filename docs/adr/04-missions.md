**Week 5** · [Original at 1a8c770](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/blob/1a8c7705283b5f3897140561b39ff68789606632/weekly/week-05/W05_Data_Model.md) · [Decision index](README.md)

**Changes through v1.0.0**

Week 6 added persistent alert rules and events. Week 7 changed the telemetry writer to batch inserts and added a scheduler prefilter. Neither change replaces database enforcement of the assignment invariant. The Compose example still requires a separate scheduled cleanup job.

---

# FleetLink Mission Data Model

## Schema and upgrade

Week 5 gives the simulated fleet persistent missions and history. PostgreSQL 16 stores the relational model; SQLAlchemy maps it, and Alembic owns every deployment schema change. The existing fleetlink_commands, fleetlink_leases and fleetlink_audit names remain stable so earlier command records retain their identity.

Revision 001 captures the Week 4 command schema and audit trigger. It also adopts a compatible existing Week 4 database without deleting records. Revision 002 adds the fleet, mission, telemetry and policy tables, backfills robot identities from legacy records, and installs foreign keys. Revision 003 adds ordered command and audit history indexes. The migration test downgrades to the old schema, removes migration bookkeeping and proves that adoption preserves a real command.

Run alembic upgrade head before starting the service. The first persistence operation can also run this same chain under a PostgreSQL advisory lock. No production schema is built with create_all. SQLite create_all remains only for isolated legacy unit tests. Take a database backup before an existing deployment upgrade.

## Entity relationships

~~~mermaid
erDiagram
    sites ||--o{ missions : site_id
    sites ||--o{ robots : site_id
    sites ||--o{ zones : site_id
    missions ||--o{ assignments : mission_id
    robots ||--o{ assignments : robot_id
    robots ||--o{ events : robot_id
    robots ||--o{ robot_zone_grants : robot_id
    zones ||--o{ robot_zone_grants : zone_id
    robots ||--o{ telemetry_rollups : robot_id
    robots ||--o{ telemetry_samples : robot_id
    zones ||--o{ waypoints : zone_id
    robots ||--o{ fleetlink_commands : robot_id
    assignments ||--o{ fleetlink_commands : assignment_id
    robots ||--o{ fleetlink_leases : robot_id
    assignments ||--o{ fleetlink_leases : assignment_id
    missions ||--o{ mission_steps : mission_id
    waypoints ||--o{ mission_steps : waypoint_id
    robots ||--o{ fleetlink_audit : robot_id
    fleetlink_commands ||--o{ fleetlink_audit : command_id
~~~

## Keys, references and concurrency

Robot, site, zone and waypoint IDs are readable strings of at most 64 characters. Missions, assignments, commands, steps, samples and events use UUID strings. Foreign keys reject orphan references. Waypoint coordinates and zone site membership are immutable through the API, so a running mission cannot silently change its route.

A unique mission_id and step_order constraint preserves ordered steps. Partial unique indexes allow at most one ACTIVE or PAUSED assignment per robot and per mission. Manual assignment locks the robot resource and mission; the queue claims candidates individually with FOR UPDATE SKIP LOCKED. Two hundred rounds of eight independent assigners check exclusivity, and a separate competing-queue test checks work distribution.

Manual mission edits use a version column and an atomic UPDATE with a matching version condition. A stale edit returns 409. Mission actions compare the version while holding the row lock. New list endpoints all use items and next_cursor, with timestamp plus ID ordering and signed cursors bound to filters. Existing live robot and legacy audit endpoints keep their earlier contracts.

The command lease_id is a historical authority snapshot rather than a foreign key to the mutable lease identity. Assignment current_command_id is an application-checked pointer; the command's assignment_id supplies the relational foreign key without a circular dependency. Result application checks that the command is still the assignment's current command and records an application receipt.

## Mission execution and recovery

Missions support ONESHOT and looping PATROL steps. Assignment requires a matching site, every zone grant, enough battery, commands-v1 and simulated-motion capabilities, and a non-OFFLINE observation received within 2.5 seconds. A stop-only Java client cannot receive a motion mission. The worker checks the queue each second and issues steps through the existing durable command path.

An active assignment owns a short internal control lease, renewed while the robot remains eligible. State changes and lease mutations produce audit entries. Only a robot COMMAND_RESULT, or the equivalent robot-confirmed reconnect outcome, advances a step. Sending, acknowledging, reaching a server deadline or receiving telemetry never implies mission completion. Applying the same result twice leaves progress unchanged.

Pause and cancel revoke mission control and cancel active delivery. Resume waits for a confirmed outcome before issuing a new command for an unfinished step. A completed step can still be recorded while paused. A cancelled command caused by an operator pause leaves the mission paused. Robot rejection, failure or expiry fails the assignment. A server timeout without a robot outcome pauses the mission for reconciliation.

## Retention and location privacy

Rover raw telemetry and events are retained for seven days by default. One-minute position and battery aggregates are retained for ninety days. Fari overrides these defaults to one day of raw history and seven days of aggregates. Policies are configurable through the authenticated retention endpoint. Historical API reads enforce the current windows even when a physical cleanup run is delayed.

The retention command defaults to dry-run. Apply mode aggregates eligible old samples and deletes expired raw rows, expired rollups and events in one transaction under an advisory lock. Repeated runs do not double-count samples. Cutoffs align to complete UTC minutes. A cron-invoked command or equivalent scheduled job must run regularly to reclaim storage; the runbook shows the invocation and logs.

Rollups store sample counts, sums, and battery minimum and maximum. History calculates weighted means across stored rollups and remaining raw samples. Raw and ten-second history cover the raw retention window. One-minute history covers the longer window. Heading and categorical mode are not averaged. Expired replay data cannot recreate a location record after its allowed raw window.

Fari's default event client sends no pose stream, and the seed generator creates no Fari pose samples. An explicitly configured Fari telemetry producer still receives the shorter location policy. Location means remain sensitive data. Mission waypoint configuration, command targets and immutable audit entries have separate purposes and are not purged by the telemetry job. Operator tokens are development credentials, and all authenticated operators currently share application access; production role and retention approval remains a deployment concern.

## Index evidence and storage choice

The fixed seed fixture spans fourteen days, thirty robots, three sites and three thousand historical missions. Rover sampling every sixty seconds keeps the fixture bounded at 544,320 telemetry rows; live simulator ingestion remains five samples per second by default. The seed CLI accepts an explicit end date and stable namespace for repeatability. All data is synthetic.

Median of three warmed EXPLAIN ANALYZE BUFFERS runs after ANALYZE and explicit BRIN range summarization. Before: query indexes and step-order constraint removed transactionally, then rolled back. Other integrity constraints retained. Planner settings unchanged. The initial BRIN plan is also retained so bulk-load maintenance effects remain visible.

A B-tree on robot_id, captured_at and sample_id supports per-robot ordered history. A BRIN index on captured_at supports broad time scans on the append-oriented telemetry table. This phase keeps one telemetry table instead of time partitions: the measured fixture is manageable with these indexes and avoids adding partition lifecycle operations before their need is measured. The step-order unique constraint also supplies its required composite index.

BRIN summaries need maintenance after bulk loading. An initial unsummarized fixture required excessive heap rechecks. The seed and measurement scripts now call brin_summarize_new_values, and the result file retains the initial plan as well as maintained before/after plans. Normal table vacuuming also summarizes new ranges. Reference: PostgreSQL 16 BRIN introduction, https://www.postgresql.org/docs/16/brin-intro.html.

The following are database execution times, not HTTP response latency or a production throughput guarantee. The complete plans, row counts and buffer statistics are saved in query_plans.json and the worked-query document. Small sub-millisecond differences are sensitive to caching and scheduling; indexes are not claimed to improve every possible query. Legacy robot-only indexes remain for compatibility with existing read paths; uniqueness indexes enforce correctness independently of speed.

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

## Column reference

PK marks a primary-key component. FK identifies the referenced table and column. YES in Nullable permits SQL NULL. The reference is generated from the same SQLAlchemy metadata used by migrations.

### retention_policies

| Column | Type and references | Nullable |
| --- | --- | --- |
| platform | VARCHAR(16); PK | NO |
| raw_days | INTEGER | NO |
| rollup_days | INTEGER | NO |

### sites

| Column | Type and references | Nullable |
| --- | --- | --- |
| site_id | VARCHAR(64); PK | NO |
| name | VARCHAR(128) | NO |

### missions

| Column | Type and references | Nullable |
| --- | --- | --- |
| mission_id | VARCHAR(36); PK | NO |
| site_id | VARCHAR(64); FK sites.site_id | NO |
| name | VARCHAR(128) | NO |
| kind | VARCHAR(16) | NO |
| status | VARCHAR(16) | NO |
| required_capabilities | JSON | NO |
| min_battery | FLOAT | NO |
| current_step | INTEGER | NO |
| completed_cycles | INTEGER | NO |
| version | INTEGER | NO |
| created_at | TIMESTAMP WITH TIME ZONE | NO |
| updated_at | TIMESTAMP WITH TIME ZONE | NO |
| reason | VARCHAR(128) | YES |

### robots

| Column | Type and references | Nullable |
| --- | --- | --- |
| robot_id | VARCHAR(64); PK | NO |
| site_id | VARCHAR(64); FK sites.site_id | YES |
| platform | VARCHAR(16) | NO |
| capabilities | JSON | NO |
| battery | FLOAT | NO |
| link_state | VARCHAR(16) | NO |
| last_seen | TIMESTAMP WITH TIME ZONE | YES |

### zones

| Column | Type and references | Nullable |
| --- | --- | --- |
| zone_id | VARCHAR(64); PK | NO |
| site_id | VARCHAR(64); FK sites.site_id | NO |
| name | VARCHAR(128) | NO |

### assignments

| Column | Type and references | Nullable |
| --- | --- | --- |
| assignment_id | VARCHAR(36); PK | NO |
| mission_id | VARCHAR(36); FK missions.mission_id | NO |
| robot_id | VARCHAR(64); FK robots.robot_id | NO |
| status | VARCHAR(16) | NO |
| actor | VARCHAR(64) | NO |
| assigned_at | TIMESTAMP WITH TIME ZONE | NO |
| ended_at | TIMESTAMP WITH TIME ZONE | YES |
| current_command_id | VARCHAR(36) | YES |

### events

| Column | Type and references | Nullable |
| --- | --- | --- |
| event_id | VARCHAR(36); PK | NO |
| robot_id | VARCHAR(64); FK robots.robot_id | NO |
| captured_at | TIMESTAMP WITH TIME ZONE | NO |
| event_type | VARCHAR(64) | NO |
| payload | JSON | NO |

### robot_zone_grants

| Column | Type and references | Nullable |
| --- | --- | --- |
| robot_id | VARCHAR(64); PK; FK robots.robot_id | NO |
| zone_id | VARCHAR(64); PK; FK zones.zone_id | NO |

### telemetry_rollups

| Column | Type and references | Nullable |
| --- | --- | --- |
| robot_id | VARCHAR(64); PK; FK robots.robot_id | NO |
| bucket_at | TIMESTAMP WITH TIME ZONE; PK | NO |
| sample_count | INTEGER | NO |
| x_sum | FLOAT | NO |
| y_sum | FLOAT | NO |
| battery_sum | FLOAT | NO |
| velocity_sum | FLOAT | NO |
| battery_min | FLOAT | NO |
| battery_max | FLOAT | NO |

### telemetry_samples

| Column | Type and references | Nullable |
| --- | --- | --- |
| sample_id | VARCHAR(36); PK | NO |
| robot_id | VARCHAR(64); FK robots.robot_id | NO |
| session_id | VARCHAR(36) | NO |
| sample_seq | INTEGER | YES |
| captured_at | TIMESTAMP WITH TIME ZONE | NO |
| received_at | TIMESTAMP WITH TIME ZONE | NO |
| x | FLOAT | NO |
| y | FLOAT | NO |
| theta | FLOAT | NO |
| velocity | FLOAT | NO |
| battery | FLOAT | NO |
| mode | VARCHAR(32) | NO |
| replayed | BOOLEAN | NO |

### waypoints

| Column | Type and references | Nullable |
| --- | --- | --- |
| waypoint_id | VARCHAR(64); PK | NO |
| zone_id | VARCHAR(64); FK zones.zone_id | NO |
| x | FLOAT | NO |
| y | FLOAT | NO |

### fleetlink_commands

| Column | Type and references | Nullable |
| --- | --- | --- |
| command_id | VARCHAR(36); PK | NO |
| robot_id | VARCHAR(64); FK robots.robot_id | NO |
| assignment_id | VARCHAR(36); FK assignments.assignment_id | YES |
| mission_result_applied | BOOLEAN | NO |
| operator_id | VARCHAR(64) | NO |
| lease_id | VARCHAR(36) | NO |
| idempotency_key | VARCHAR(128) | NO |
| kind | VARCHAR(16) | NO |
| target | JSON | YES |
| ttl_ms | INTEGER | NO |
| issued_at | TIMESTAMP WITH TIME ZONE | NO |
| expires_at | TIMESTAMP WITH TIME ZONE | NO |
| state | VARCHAR(16) | NO |
| reason | VARCHAR(256) | YES |
| robot_status | VARCHAR(16) | YES |
| attempts | INTEGER | NO |
| last_sent_at | TIMESTAMP WITH TIME ZONE | YES |

### fleetlink_leases

| Column | Type and references | Nullable |
| --- | --- | --- |
| robot_id | VARCHAR(64); PK; FK robots.robot_id | NO |
| assignment_id | VARCHAR(36); FK assignments.assignment_id | YES |
| lease_id | VARCHAR(36) | YES |
| holder | VARCHAR(64) | YES |
| acquired_at | TIMESTAMP WITH TIME ZONE | YES |
| expires_at | TIMESTAMP WITH TIME ZONE | YES |
| presence_id | VARCHAR(36) | YES |

### mission_steps

| Column | Type and references | Nullable |
| --- | --- | --- |
| step_id | VARCHAR(36); PK | NO |
| mission_id | VARCHAR(36); FK missions.mission_id | NO |
| waypoint_id | VARCHAR(64); FK waypoints.waypoint_id | NO |
| step_order | INTEGER | NO |
| ttl_ms | INTEGER | NO |

### fleetlink_audit

| Column | Type and references | Nullable |
| --- | --- | --- |
| audit_id | INTEGER; PK | NO |
| robot_id | VARCHAR(64); FK robots.robot_id | NO |
| command_id | VARCHAR(36); FK fleetlink_commands.command_id | YES |
| actor | VARCHAR(64) | NO |
| action | VARCHAR(64) | NO |
| at | TIMESTAMP WITH TIME ZONE | NO |
| details | JSON | NO |

## Operation and boundaries

Run one gateway worker so live routing and operator presence share one process. Database locks and assignment constraints work across independent database clients, while this phase does not distribute WebSocket routing across processes. History survives a gateway restart; current robot observations must be refreshed before further assignment.

Verification includes real simulator completion and restart persistence.
