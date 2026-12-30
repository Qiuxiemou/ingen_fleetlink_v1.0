**Week 4** · [Original at 20cc8c7](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/blob/20cc8c7be661462d85153b5e35e75bbdd91bc393/weekly/week-04/W04_Command_Semantics.md) · [Decision index](README.md)

**Changes through v1.0.0**

Week 5 adopted these records through Alembic and added mission execution. Week 6 introduced the console presence stream. A disconnected display or a replayed position cannot authorize a new movement from the console. The Week 7 predictor only warns. The gateway still runs as a single worker.

---

# FleetLink Command Semantics

## Delivery and state

Commands enter PostgreSQL as QUEUED with a stable UUID, operator identity, robot ID, idempotency key, issue time and expires_at. The gateway persists SENT and a delivery attempt before writing the WebSocket frame. It retries unacknowledged commands every 500 ms while the command and lease remain valid. Robot acknowledgements record ACKED and EXECUTING. Results end in SUCCEEDED, FAILED, EXPIRED or CANCELLED.

A repeated HTTP request with the same robot, operator, key and body returns the original command. Reusing the key with a different body returns 409. The robot durably reserves the identity in its local SQLite journal before acting. A retry returns the stored status. On process restart, previously executing local entries become cancelled, so retries cannot restart abandoned motion.

A valid STOP is selected before motion deliveries and cancels pending motion records. The robot immediately preempts its current simulated motion on receipt. TCP ordering and the configured network impairment still contribute delivery delay.

~~~mermaid
stateDiagram-v2
    QUEUED --> SENT
    SENT --> ACKED
    ACKED --> EXECUTING
    EXECUTING --> SUCCEEDED
    EXECUTING --> FAILED
    EXECUTING --> EXPIRED
    EXECUTING --> CANCELLED
    QUEUED --> EXPIRED
    SENT --> EXPIRED
    ACKED --> EXPIRED
~~~

## Expiry and clock policy

TTL starts when the gateway accepts the request. It is immutable on retries. The robot estimates server offset from the midpoint of HELLO send and WELCOME receive, then refreshes it from heartbeat acknowledgements. The uncertainty bound is half the measured round trip plus 5 ms. Motion requires uncertainty at most 100 ms and absolute offset at most two seconds.

Admission checks estimated server time plus uncertainty against expires_at and the lease deadline. The robot checks again after the durable journal reservation, before beginning an action. Execution also has a monotonic deadline, and each kinematics step is bounded by the remaining command and lease time. Updated clock estimates can tighten the command deadline.

A command arriving after expiry reports expired and has execution_count zero. An unsafe clock produces rejected with CLOCK_UNCERTAIN. An unsafe-clock STOP also causes protective SAFE_HOLD. Movement ends on its deadline even if it has not reached the target.

## Reconnect reconciliation

HELLO for commands-v1 includes a snapshot of mode, executing command ID and up to 64 recent terminal outcomes. Rover snapshots also include pose. The gateway matches this snapshot against persisted active commands. A known terminal outcome completes the record. An elapsed TTL expires it. Confirmed ongoing execution restores EXECUTING. Abandoned execution becomes CANCELLED. Unconfirmed deliveries that remain valid return to QUEUED with the original identity.

On transport loss, an EXECUTING command is presented as ACKED with RECONNECT_PENDING until reconciliation, and the robot view clears its executing ID. Terminal states remain terminal. A late result is retained separately as robot_status and a ROBOT_RESULT audit entry, preserving the observed robot outcome even when the gateway delivery deadline has already elapsed. Older outcomes remain in the robot journal beyond the bounded reconnect snapshot.

The local deadman uses heartbeat ACKs and a 2.5-second monotonic timeout. Command-enabled simulation uses at least 20 kinematics updates per second. Missing ACKs cancels current motion and enters SAFE_HOLD. Reconnection permits a fresh authorized command after the session is restored.

## Control leases and operator identity

Development operator tokens are configured by OPERATOR_TOKENS and supplied as Bearer credentials. Open /v1/operators/presence and send application pings at intervals below ten seconds. Acquire or renew control with POST /v1/robots/{id}/lease and release it with DELETE on the same resource.

A PostgreSQL resource row is inserted before SELECT FOR UPDATE, so the first simultaneous acquisition is serialized as well as later renewals. Exactly one holder can own the robot. Commands from a non-holder return 409. Presence identities distinguish a new operator connection from the cleanup of an older connection.

Lease expiry or operator disconnection cancels active command records and sends SAFE_HOLD. Each command also carries a local lease deadline, refreshed by matching heartbeat metadata after renewal. The robot stops locally when this deadline lapses, including when the gateway or network is unavailable.

## Audit and failure handling

Command and lease mutations commit with an audit entry in the same database transaction. The append-only audit records the actor, timestamp, robot, command identity, action and transition details. Database triggers reject UPDATE and DELETE of audit rows. The API exposes ordered, paginated audit reads.

Storage failure returns 503 for control operations. A command-enabled link enters protective hold and reconnects when storage becomes available. Gateway restart preserves command and audit rows. A robot then establishes a new link session and reconciles its durable journal. Development tokens and local journal files belong in private runtime configuration.

## Week 3 migration

The REST command placeholder now accepts an authenticated request with idempotency_key and an optional ttl_ms, which defaults to 5000. Successful submission returns 202 and a persisted command resource. Operator presence and a valid lease are required. Clients poll the command resource for terminal state and robot_status.

Robot clients opt into command delivery through commands-v1, supply a reconnect snapshot and handle SAFETY and the SAFE_HOLD mode. COMMAND adds immutable identity and UTC deadline fields plus lease metadata. COMMAND_ACK can report ACKED or EXECUTING. COMMAND_RESULT adds expired and failed outcomes. Read-only clients retain their earlier HELLO and WELCOME exchange.

## Scope boundaries

This implementation controls synthetic robots through one gateway worker. PostgreSQL row locks enforce lease ownership, while robot routing and live operator presence belong to that worker. The Python simulator provides motion and recovery workloads. The Java 17 reference supports stationary telemetry and STOP commands to demonstrate the language-neutral contract.

Mission scheduling and historical telemetry storage are planned for Week 5, and the operator console for Week 6. Device-specific production credentials, transport security deployment and household-data retention controls require a later deployment design. The midpoint live demonstration and supervisor-signed review remain deferred.
