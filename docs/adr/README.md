# Architecture decisions

## Decisions by topic

- [0001 · Keep one bidirectional connection per rover](0001-transport.md)
- [0002 · Store missions and bounded history in PostgreSQL](0002-storage-engine.md)
- [0003 · Retry an unconfirmed command under its original identity](0003-delivery-semantics.md)
- [0004 · Track the heartbeat separately from sample freshness](0004-liveness-timeouts.md)
- [0005 · Continue history reads from the last ordered pair](0005-pagination.md)

## Original design records

Each entry preserves the published text from the named commit. The release note above it explains what changed later. Future decisions should link back to the superseded record.

| Record | Source commit |
| --- | --- |
| [Week 1 · Transport, storage and delivery](01-architecture.md) | [569e854](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/blob/569e854bf0046f5080b8d0dac953d0f16d36e856/docs/W01_Architecture_Decisions.md) |
| [Week 3 · Liveness, resumption and replay](02-resilience.md) | [5c1ad45](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/blob/5c1ad458b0a7bd54eef19d99d6b78ed0394630c3/docs/W03_Resilience_Design.md) |
| [Week 4 · Deadlines, leases and durable outcomes](03-commands.md) | [20cc8c7](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/blob/20cc8c7be661462d85153b5e35e75bbdd91bc393/weekly/week-04/W04_Command_Semantics.md) |
| [Week 5 · Mission claims, history and retention](04-missions.md) | [1a8c770](https://github.com/Qiuxiemou/ingen_fleetlink_v1.0/blob/1a8c7705283b5f3897140561b39ff68789606632/weekly/week-05/W05_Data_Model.md) |

See the [measurement report](../../weekly/week-07/README.md) and [operating limits](../../README.md#limits-and-handoff) before applying the original sizing assumptions.
