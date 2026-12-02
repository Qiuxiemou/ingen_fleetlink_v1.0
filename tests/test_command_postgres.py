import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.models.protocol import SubmitCommand
from app.services.commands import CommandStore, Conflict


def test_postgres_lease_race_100_times_and_audit_guard() -> None:
    url = os.getenv("FLEETLINK_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set FLEETLINK_TEST_DATABASE_URL for PostgreSQL concurrency checks")
    engine = create_engine(url)
    first, second = CommandStore(engine), CommandStore(engine)
    first.ensure()
    second.ensure()
    namespace = str(uuid4())[:8]

    def acquire(store: CommandStore, robot_id: str, operator: str) -> bool:
        try:
            store.lease(robot_id, operator, 15)
            return True
        except Conflict:
            return False

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            for trial in range(100):
                robot_id = f"race-{namespace}-{trial}"
                left = pool.submit(acquire, first, robot_id, "alice")
                right = pool.submit(acquire, second, robot_id, "bob")
                assert int(left.result()) + int(right.result()) == 1
                acquired = [
                    entry
                    for entry in first.audit(robot_id)
                    if entry["action"] == "LEASE_ACQUIRED"
                ]
                assert len(acquired) == 1
        robot_id = f"durable-{namespace}"
        first.lease(robot_id, "alice", 15)
        row = first.submit(
            robot_id,
            "alice",
            SubmitCommand(
                command="STOP",
                idempotency_key="persisted-command",
            ),
        )
        other_engine = create_engine(url)
        try:
            from uuid import UUID

            restored = CommandStore(other_engine).get(robot_id, UUID(row["command_id"]))
            assert restored is not None and restored["state"] == "QUEUED"
        finally:
            other_engine.dispose()
        with pytest.raises(DBAPIError), engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE fleetlink_audit SET actor='tampered' WHERE robot_id=:robot"
                ),
                {"robot": robot_id},
            )
    finally:
        engine.dispose()
