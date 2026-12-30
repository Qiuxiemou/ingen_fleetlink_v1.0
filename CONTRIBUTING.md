# Contributing to FleetLink

Start with the [five-command stack](README.md#run-the-full-stack) for a known configuration. Keep experiments on a separate database. Do not run tests, relay cuts or seed jobs against a shared deployment.

## Development

Use Python 3.11, uv, Node 22 with npm, Docker Compose v2 and PostgreSQL 16. From the repository root run `uv sync --locked`. In `console/` run `npm ci`. Keep the lock files in the same change as dependency edits.

For a host gateway, copy `.env.example` to an ignored `.env`. Set `DATABASE_URL` to a local database and assign independent random values to `ROBOT_DEV_TOKEN` and `CURSOR_SECRET`. Map a test identity to another random token in the `OPERATOR_TOKENS` JSON object. Generate each value separately with `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"` in a private terminal. Restart the process after configuration changes. See [the command runbook](weekly/week-04/README.md) for operator presence.

```sh
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --ws-max-size 32768
```

In a second terminal start `uv run python -m simulator.run simulator/scenario.yaml --seconds 10`. Inspect [OpenAPI](http://127.0.0.1:8000/docs) and [the live registry](http://127.0.0.1:8000/v1/robots). The [console guide](console/README.md) covers development proxy settings. Use one gateway worker.

## Verification

Start a disposable local database. The example password is for this loopback test instance only.

```sh
docker run -d --rm --name fleetlink-test-db -p 127.0.0.1:55432:5432 -e POSTGRES_USER=fleetlink -e POSTGRES_PASSWORD=ci_test_only -e POSTGRES_DB=fleetlink_test postgres:16
```

Set both `FLEETLINK_TEST_DATABASE_URL` and `DATABASE_URL` in the test shell to `postgresql+psycopg://fleetlink:ci_test_only@127.0.0.1:55432/fleetlink_test`. Never reuse a database containing important records. Without the test variable, database checks can be skipped.

```sh
uv lock --check
uv run ruff check .
uv run black --check .
uv run mypy app simulator
uv run pytest -v --cov=app --cov=simulator --cov-report=term-missing
uv run alembic upgrade head
uv run alembic check
npm --prefix console run build
npm --prefix console test
```

Stop this disposable instance with `docker stop fleetlink-test-db`. The [CI workflow](.github/workflows/ci.yml) also exercises migrations, mission allocation, Chromium, outages, command safety, Java 17 and a separate full Compose boot. Its optional failure probe is only for a manual test on a temporary branch.

## Review checklist

1. Branch from current main. Describe the behaviour change, how to reproduce it, failure handling and test evidence. Include a regression test with a bug fix.
2. Keep v1 REST and WebSocket clients compatible. Document any migration and test at least one old client. Add an Alembic revision for every schema change. Record design changes in [the decision index](docs/adr/README.md) without replacing earlier reasoning.
3. Use synthetic examples. Keep environment files, recordings of credentials, database dumps, employer documents and private reviews out of Git. Review screenshots, notebook output and binary metadata before sharing.
4. Run `gitleaks git . --log-opts="--all" --redact` with version 8.28.0 or a reviewed successor. Review every finding privately. Use the [release procedure](weekly/week-08/README.md#release-checks) for a clean-tree check. Report suspected credentials privately to the maintainer, revoke them and coordinate cleanup before publication.
5. Request review and wait for both CI jobs. Keep release tags on the exact reviewed commit. Document test hardware, commands, sample sizes and raw results with performance claims.
