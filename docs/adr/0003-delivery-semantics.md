# 0003 · Retry an unconfirmed command under its original identity

[Decision index](README.md) · [Full original record](01-architecture.md)

## Week 1, ADR 3 · Command delivery

> Design for at-least-once delivery with robot-side deduplication by command ID and expiry checked before execution. In the baseline, 20 robots at 0.1 command/s each produce two commands per second before acknowledgements and retries. A lost acknowledgement can make a successful execution look like a failed delivery. At-most-once initiation leaves that ambiguity unresolved and prevents a safe retry.
>
> Keep the ID and expiry unchanged on retry. A duplicate should report the known state without restarting motion. Stop retrying by expiry and surface an unknown outcome when a disconnect prevents confirmation. The simulator protocol establishes IDs and result shapes. Delivery, expiry, and deduplication are planned follow-up work.

## Implementation through v1.0.0

The [Week 4 implementation decision](03-commands.md) defines the command journal, lease, immutable UTC expiry and late-result audit record. Retries stop when authority or time runs out. The [gateway](../../app/services/commands.py) and [simulated rover](../../simulator/command_safety.py) each enforce their own checks.

[Lifecycle tests](../../tests/test_command_lifecycle.py), [lease races](../../tests/test_command_postgres.py) and [impairment checks](../../scripts/verify_commands.py).
