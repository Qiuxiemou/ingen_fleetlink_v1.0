# Fari Protocol Gap Analysis

## Scenario and shared behavior

I evaluated the protocol using a synthetic indoor companion scenario for Fari. The scenario assumes home Wi-Fi, caregiver supervision and interactions that produce events instead of a continuous patrol position stream. It uses generated data and an artificial coordinate frame.

The existing versioned envelope, robot identity, heartbeat, session recovery, command UUID, expiry and exclusive lease generalize to this scenario. A caregiver still needs an auditable command result, and an interrupted command still needs a safe outcome. The same single-worker gateway and operator token mechanism support the synthetic scenario.

## Gap and minimal implementation

The Rover simulator continuously emits pose-bearing telemetry. Using that default for an indoor companion would expose a repeated location stream and would make a quiet interaction period look like missing application data. Heartbeat liveness needs to work independently of that stream.

I added an optional platform field with rover and fari values and an EVENT message with event_type, mode and battery. The event schema rejects additional fields. The Fari YAML scenario sets telemetry_hz to zero and emits STATUS_CHANGED only when the mode changes. INTERACTION_STARTED and INTERACTION_ENDED are also defined event types for future producers.

Fari reconnect snapshots omit pose and retain mode, executing command identity and terminal outcomes. GET /v1/robots/{id}/events/latest exposes the latest event. The automated check verifies a real event reaches the gateway while the latest-telemetry endpoint reports no sample. Robot IDs use a Fari prefix so both platform scenarios can coexist.

## Privacy and deferred work

The default event and snapshot path carries no location coordinates. Operator-issued MOVE_TO targets remain part of persisted command records, and authorized operators can read audit records. Production household privacy therefore also needs retention limits, role-based access and a deployment security design.

Event history storage, interaction-specific commands, caregiver role distinctions and consent controls are deferred because this phase validates the communication and command contract. The event implementation retains the latest sample in memory. The later persistence and console phases can add retention and interaction workflows with explicit policies.
