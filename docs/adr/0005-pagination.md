# 0005 · Continue history reads from the last ordered pair

[Decision index](README.md) · [Full original record](04-missions.md)

## Week 5 · Keys, references and concurrency

> Manual mission edits use a version column and an atomic UPDATE with a matching version condition. A stale edit returns 409. Mission actions compare the version while holding the row lock. New list endpoints all use items and next_cursor, with timestamp plus ID ordering and signed cursors bound to filters. Existing live robot and legacy audit endpoints keep their earlier contracts.

## Implementation through v1.0.0

The [history service](../../app/services/history.py) uses signed, filter-bound continuation tokens. The ID resolves ties between timestamps. A change to the signing key invalidates earlier cursors. Continue with the same filters or start a fresh query. Concurrent changes can still alter the underlying rows between pages.

[Store tests](../../tests/test_mission_store.py) and [worked requests](../../weekly/week-05/W05_Query_Examples.md).
