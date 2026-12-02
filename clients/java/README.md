# Java 17 reference client

This finite reference client demonstrates the versioned link with Java's native java.net.http.WebSocket. It handshakes, sends heartbeats and stationary telemetry, and acknowledges STOP commands through the full lifecycle. It advertises stop-only, so MOVE_TO and DOCK submissions receive COMMAND_UNSUPPORTED from the gateway.

Run `mvn package` with Java 17. On Linux, run `java -cp 'target/classes:target/dependency/*' FleetLinkClient`. On Windows use `java -cp 'target/classes;target/dependency/*' FleetLinkClient`.

Set ROBOT_DEV_TOKEN to the gateway's local robot token. GATEWAY_URL defaults to ws://127.0.0.1:8000/v1/link, ROBOT_ID defaults to java-reference, and DURATION_SECONDS defaults to 30. JAVA_STATE_FILE defaults to .fleetlink-state/java-reference.json and stores completed command identities for duplicate suppression across runs.

Use an authenticated operator presence connection and lease before posting STOP through the REST API. The client checks UTC expiry and clock uncertainty. It reports SAFE_HOLD after missing heartbeat acknowledgements. The Python simulator supplies the kinematics, automatic reconnection, and impairment workloads.

The project verification script `uv run python -m scripts.verify_java` starts a temporary gateway and tests the compiled client inside a Java 17 Docker image. Set FLEETLINK_TEST_DATABASE_URL to the isolated test PostgreSQL instance first. Run this check after the network matrix so the two single-worker test gateways use the database sequentially.

The WebSocket listener behavior follows [Java 17 documentation](https://docs.oracle.com/en/java/javase/17/docs/api/java.net.http/java/net/http/WebSocket.Listener.html).
