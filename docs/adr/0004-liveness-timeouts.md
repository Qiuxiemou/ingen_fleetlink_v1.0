# 0004 · Track the heartbeat separately from sample freshness

[Decision index](README.md) · [Full original record](02-resilience.md)

## Week 3 · Resilience design

> The gateway and simulator use a one-second heartbeat interval and monotonic timers. A link becomes DEGRADED after 1.5 seconds without a heartbeat and OFFLINE after 2.5 seconds. The receive loop wakes every 250 ms, giving a nominal worst-case detection time of 2.75 seconds against the three-second target. A socket close immediately marks the transport disconnected. The API preserves the existing connected/disconnected field and adds ONLINE/DEGRADED/OFFLINE under `link.state`.
>
> RTT is measured by gateway heartbeat probes and matching acknowledgements. The EWMA uses alpha 0.2. Jitter uses alpha 0.125 on the absolute difference between successive RTT samples. Three consecutive samples with EWMA RTT above 500 ms or jitter above 150 ms degrade the link. Three consecutive healthy samples recover ONLINE. These thresholds provide hysteresis under isolated retransmissions. The API also exposes heartbeat age, source sample age, frame gap ratio, session resumptions, and telemetry replay counters. Source sample age assumes synchronized UTC, while heartbeat deadlines always use monotonic time.

## Implementation through v1.0.0

The [quality estimator](../../app/services/link_quality.py) tracks the heartbeat and latency separately. The [console](../../console/live.ts) also checks sample age, replay and offline status. The [Week 4 local deadman](03-commands.md) protects the simulated rover if the gateway stops responding. The predictor never changes these thresholds.

[Resilience tests](../../tests/test_resilience.py) and [browser checks](../../console/smoke.spec.ts).
