# Week 4 submission

- [Command semantics](W04_Command_Semantics.docx) and [GitHub-readable specification](W04_Command_Semantics.md)
- [Fari gap analysis](W04_Fari_Gap_Analysis.docx) and [GitHub-readable analysis](W04_Fari_Gap_Analysis.md)
- [Command safety test report](W04_Test_Report.md)
- [Network matrix raw results](results/command_safety.json)
- [Java reference verification](results/java_reference.json)
- [Engineering log](../Wk-04-Log.md)
- [Java 17 reference client](../../clients/java/README.md)
- [Regression tests](../../tests/test_command_lifecycle.py)
- [PostgreSQL concurrency tests](../../tests/test_command_postgres.py)

The midpoint live demonstration and supervisor-signed evaluation are pending. This submission provides the implementation and verification material.

## Run the command-enabled service

Install the locked dependencies with `uv sync --locked`. Start a local PostgreSQL database and set DATABASE_URL in .env to its connection string. For a disposable local example, run the following command and use `postgresql+psycopg://fleetlink:change_me@127.0.0.1:55432/fleetlink`.

~~~sh
docker run --rm --name fleetlink-dev-db -p 127.0.0.1:55432:5432 -e POSTGRES_USER=fleetlink -e POSTGRES_PASSWORD=change_me -e POSTGRES_DB=fleetlink postgres:16
~~~

Generate separate robot and operator development tokens with `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"`. Set ROBOT_DEV_TOKEN and an OPERATOR_TOKENS mapping such as `{"alice":"your-generated-operator-token"}` in your private .env. The gateway creates its command, lease, and audit tables when command storage is first used. Run one gateway worker.

~~~sh
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 32768
~~~

In a second terminal run `uv run python -m simulator.run simulator/scenario.yaml`. This command-enabled scenario stores duplicate-suppression records under .fleetlink-state, which Git ignores. Start the event-only Fari scenario with `uv run python -m simulator.run simulator/fari.yaml`.

In a third PowerShell terminal, set `$env:OPERATOR_TOKEN='your-generated-operator-token'`. Use `uv run python -m scripts.operator_client sim-0001 STOP`, or `uv run python -m scripts.operator_client sim-0001 MOVE_TO --x 2 --y 0 --ttl-ms 10000`. The client maintains operator presence, acquires and renews the lease, waits for the terminal state, and releases control on exit.

## API additions

| Endpoint | Behavior |
| --- | --- |
| WebSocket /v1/operators/presence | Authenticated operator connection, application ping interval below ten seconds |
| POST /v1/robots/{id}/lease | Acquire or renew exclusive control |
| DELETE /v1/robots/{id}/lease | Release the current holder's control |
| POST /v1/robots/{id}/commands | Return 202 with the persisted command, using idempotency_key and ttl_ms |
| GET /v1/robots/{id}/commands/{command_id} | Read lifecycle state and the observed robot_status |
| GET /v1/robots/{id}/audit?after=0 | Read up to 500 ordered audit entries after an audit ID |
| GET /v1/robots/{id}/events/latest | Read the latest event-style status |

Operator HTTP requests use Authorization Bearer credentials. A non-holder receives 409. The commands-v1 protocol carries expiry, lease identity, lease expiry, and a reconnect snapshot. Existing read-only clients retain their original handshake. Fari events use only event_type, mode and battery. Rover reconnect snapshots include pose, while the default Fari snapshot omits it.

## Reproduce verification

Set FLEETLINK_TEST_DATABASE_URL to an isolated PostgreSQL instance and run `uv run pytest -v --cov=app --cov=simulator --cov-report=term-missing`. The PostgreSQL test races two independent stores for one lease 100 times and checks audit immutability.

Start the network lab with `docker compose -f lab/compose.yaml up --build -d` and run `uv run python -m scripts.verify_commands`. It exercises all 14 Week 3 profiles. Run `mvn package` under clients/java and then `uv run python -m scripts.verify_java` to test the Java client, or use the Docker build described in its README. Run these live checks sequentially because they each own a single-worker gateway using the same isolated database.

Rebuild the documents with `uv run --group report python -m scripts.build_week4_documents`. The Word files and Markdown specifications are generated from the same content.
