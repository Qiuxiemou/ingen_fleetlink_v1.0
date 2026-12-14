# FleetLink operator console

Use Node 22 or 24, Python 3.11, uv and an isolated PostgreSQL 16 database. Run commands from the repository root. Set DATABASE_URL, ROBOT_DEV_TOKEN, OPERATOR_TOKENS and CURSOR_SECRET in the private .env as described in the [database guide](../weekly/week-05/README.md). Set FLEET_STORE_ENABLED=true. Use a different operator token per person.

```sh
uv sync --locked
uv run alembic upgrade head
npm ci --prefix console
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start each of these in its own terminal.

```sh
uv run python -m simulator.run simulator/scenario.yaml
npm run dev --prefix console
```

Open http://127.0.0.1:5173 and enter one operator token value. The token stays in page memory. The Vite proxy forwards HTTP and WebSocket requests to the gateway. Set FLEET_API to override its default local address. Use one gateway worker for the live registry and presence. For remote deployment terminate TLS and forward /v1 including WebSocket upgrades on the same origin. Serve console/dist from the web host after running the build.

Select a robot in the list or on the map. Site selection filters the subscription. The map follows the selected site and uses the mission waypoints as its route geometry. Use the Week 5 provisioning example to assign a site and create missions. Robot details show the last 150 distinct telemetry samples seen by this tab. The live feed includes up to 100 recent missions, 100 recent events and 50 recent commands before subscription filtering. The history endpoints provide pagination for older records.

## Tests and rehearsal

Set FLEETLINK_TEST_DATABASE_URL in the shell to a PostgreSQL test database where this user may create a schema. The harness creates and removes a random schema for each run. It starts Vite on 15173, an isolated gateway on 18806 and a TCP relay on 18807. Keep these ports available.

```sh
npm run build --prefix console
npm test --prefix console
cd console
npx playwright install chromium
cd ..
uv run python -m scripts.verify_console
uv run python -m scripts.verify_console --record
```

The final invocation adds English captions and viewing pauses. Find the source recording in console/.recordings/demo.webm and measurements in console/test-results/measurements.json. Encode with FFmpeg for distribution.

```sh
ffmpeg -ss 1 -i console/.recordings/demo.webm -an -c:v libx264 -crf 19 -pix_fmt yuv420p -movflags +faststart W06_Demo_Recording.mp4
```

## Stream

Connect to /v1/console. Send a JSON object with token, optional site_id, optional robot_ids and control (default false). A control connection registers operator presence and excludes another controlling session with that identity. Read-only observers can share the stream. Scope filters select data and do not grant permissions.

Each frame carries sequence, server_ms, sampled_at, robots, missions, events and commands. Reply with `{"ack":12,"subscribe":{"site_id":"Harbor","robot_ids":["Rover-0001"]}}` using the actual sequence. Omit subscribe to retain the current scope. The gateway stores one shared current snapshot. After each acknowledgement it skips superseded frames. A ten-second timeout drops a stalled subscriber. The React client reconnects after transport loss, clears local control on disconnect and ages telemetry independently.

## Alert API

Authenticate REST calls with the operator bearer token. POST /v1/rules creates an ID. PUT /v1/rules/{id} replaces or creates a named policy. GET /v1/rules lists policies and DELETE /v1/rules/{id} removes one. A changed policy starts new timers on the next evaluation. No policies are enabled implicitly. The browser test provisions five rules via the API.

```sh
curl -X PUT http://127.0.0.1:8000/v1/rules/weak-link -H "Authorization: Bearer $OPERATOR_TOKEN" -H "Content-Type: application/json" -d '{"kind":"LINK_DEGRADED","site_id":"Harbor","severity":"warning","duration_seconds":2,"cooldown_seconds":60}'
curl -H "Authorization: Bearer $OPERATOR_TOKEN" 'http://127.0.0.1:8000/v1/events?event_type=ALERT&limit=20'
curl -X POST -H "Authorization: Bearer $OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/events/$EVENT_ID/acknowledge"
```

Policies support site_id, robot_id, platform, enabled, severity (info, warning or critical), duration_seconds and cooldown_seconds. LOW_BATTERY uses battery_percent. STEP_STALLED uses expected_seconds since the latest mission progress or status change. MISSION_OFFLINE requires an active assignment. LINK_DEGRADED follows the gateway link badge. COMMAND_EXPIRED and INTERACTION_STARTED evaluate retained events after the configured delay. The event scan overlaps by ten seconds and records processed IDs. Events arriving later than this scan window can be missed by the alert evaluator. Raw events remain available subject to retention.

GET /v1/events supports robot_id, event_type, start, end, limit and cursor. Continue with next_cursor and identical filters. Acknowledgement preserves the first operator and UTC timestamp. A continuous condition fires once until cleared. Cooldown suppresses repeat notices per rule and robot. The [operator notes](../weekly/week-06/W06_Operator_UX_Notes.docx) explain the controls and example policies.
