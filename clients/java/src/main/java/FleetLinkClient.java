import com.google.gson.*;
import java.net.URI;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;

/** Finite Java 17 protocol reference client with durable STOP deduplication. */
public final class FleetLinkClient implements WebSocket.Listener {
    private record Probe(Instant wall, long nanos) {}
    private final Gson gson = new GsonBuilder().serializeNulls().create();
    private final CompletableFuture<Void> welcomed = new CompletableFuture<>();
    private final Map<Long, Probe> probes = new ConcurrentHashMap<>();
    private final StringBuilder fragments = new StringBuilder();
    private final String robot = System.getenv().getOrDefault("ROBOT_ID", "java-reference");
    private final Path stateFile = Path.of(System.getenv().getOrDefault(
        "JAVA_STATE_FILE", ".fleetlink-state/java-reference.json"));
    private final JsonObject outcomes;
    private WebSocket socket;
    private String session;
    private long tx = 0, rx = 0;
    private Probe hello;
    private double offsetSeconds, uncertaintySeconds = Double.POSITIVE_INFINITY;
    private volatile String mode = "SAFE_HOLD";
    private volatile long lastAck = System.nanoTime();
    private int executions = 0;
    private volatile Throwable failure;

    private FleetLinkClient() throws Exception {
        outcomes = Files.exists(stateFile)
            ? JsonParser.parseString(Files.readString(stateFile)).getAsJsonObject()
            : new JsonObject();
    }

    private static JsonObject object(Object... pairs) {
        JsonObject value = new JsonObject();
        Gson json = new Gson();
        for (int i = 0; i < pairs.length; i += 2) {
            value.add((String) pairs[i], json.toJsonTree(pairs[i + 1]));
        }
        return value;
    }

    private synchronized void send(String kind, JsonObject payload) {
        JsonObject frame = object(
            "protocol_version", 1, "msg_type", kind, "robot_id", robot,
            "seq", ++tx, "sent_at", Instant.now().toString(), "payload", payload);
        frame.add("session_id", session == null ? JsonNull.INSTANCE : new JsonPrimitive(session));
        if (kind.equals("HEARTBEAT")) {
            probes.put(tx, new Probe(Instant.now(), System.nanoTime()));
            probes.keySet().removeIf(seq -> seq < tx - 32);
        }
        socket.sendText(gson.toJson(frame), true).join();
    }

    private void clock(String serverTime, Probe probe) {
        double rtt = (System.nanoTime() - probe.nanos()) / 1e9;
        Instant midpoint = probe.wall().plusNanos((long) (rtt * 5e8));
        offsetSeconds = Duration.between(midpoint, Instant.parse(serverTime)).toNanos() / 1e9;
        uncertaintySeconds = rtt / 2 + 0.005;
    }

    private void command(JsonObject payload) throws Exception {
        String id = payload.get("command_id").getAsString();
        String key = payload.get("idempotency_key").getAsString();
        if (outcomes.has(key)) {
            JsonObject previous = outcomes.getAsJsonObject(key);
            if (!previous.get("command_id").getAsString().equals(id)) {
                send("COMMAND_RESULT", object("command_id", id, "status", "rejected",
                                             "reason", "IDEMPOTENCY_CONFLICT"));
            } else {
                send("COMMAND_RESULT", previous);
            }
            return;
        }
        Instant now = Instant.now().plusNanos((long) (offsetSeconds * 1e9));
        Instant expiry = Instant.parse(payload.get("expires_at").getAsString());
        String status = "completed", reason = null;
        if (!expiry.isAfter(now)) {
            status = "expired"; reason = "ARRIVED_AFTER_EXPIRY";
        } else if (uncertaintySeconds > 0.1 || Math.abs(offsetSeconds) > 2) {
            status = "rejected"; reason = "CLOCK_UNCERTAIN";
        } else if (!payload.get("command").getAsString().equals("STOP")) {
            status = "rejected"; reason = "REFERENCE_STOP_ONLY";
        } else if (!expiry.isAfter(now.plusNanos((long) (uncertaintySeconds * 1e9)))) {
            status = "expired"; reason = "DEADLINE_UNCERTAIN";
        }
        JsonObject result = object("command_id", id, "status", status);
        if (reason != null) result.addProperty("reason", reason);
        // Persist the terminal identity before reporting or applying the simulated STOP.
        outcomes.add(key, result);
        Files.createDirectories(stateFile.toAbsolutePath().getParent());
        Path temporary = stateFile.resolveSibling(stateFile.getFileName() + ".tmp");
        Files.writeString(temporary, gson.toJson(outcomes), StandardCharsets.UTF_8);
        Files.move(temporary, stateFile, StandardCopyOption.REPLACE_EXISTING);
        if (status.equals("completed")) {
            mode = "STOPPED";
            executions++;
            send("COMMAND_ACK", object("command_id", id, "state", "ACKED"));
            send("COMMAND_ACK", object("command_id", id, "state", "EXECUTING"));
        }
        send("COMMAND_RESULT", result);
    }

    @Override public void onOpen(WebSocket webSocket) {
        socket = webSocket;
        webSocket.request(1);
    }

    @Override public CompletionStage<?> onText(WebSocket webSocket, CharSequence text, boolean last) {
        try {
            fragments.append(text);
            if (fragments.length() > 16384) throw new IllegalStateException("Frame too large");
            if (last) {
                String raw = fragments.toString();
                fragments.setLength(0);
                if (raw.getBytes(StandardCharsets.UTF_8).length > 16384)
                    throw new IllegalStateException("Frame too large");
                JsonObject frame = JsonParser.parseString(raw).getAsJsonObject();
                if (frame.get("msg_type").getAsString().equals("ERROR"))
                    throw new IllegalStateException(frame.getAsJsonObject("payload").get("code").getAsString());
                if (frame.get("protocol_version").getAsInt() != 1
                    || frame.get("seq").getAsLong() != ++rx
                    || !frame.get("robot_id").getAsString().equals(robot))
                    throw new IllegalStateException("Invalid envelope");
                String kind = frame.get("msg_type").getAsString();
                JsonObject payload = frame.getAsJsonObject("payload");
                if (kind.equals("WELCOME")) {
                    session = payload.get("session_id").getAsString();
                    if (!session.equals(frame.get("session_id").getAsString()))
                        throw new IllegalStateException("Invalid session");
                    clock(payload.get("server_time").getAsString(), hello);
                    welcomed.complete(null);
                } else {
                    if (!session.equals(frame.get("session_id").getAsString()))
                        throw new IllegalStateException("Session mismatch");
                    switch (kind) {
                        case "HEARTBEAT" -> send("HEARTBEAT_ACK",
                            object("ack_seq", frame.get("seq").getAsLong()));
                        case "HEARTBEAT_ACK" -> {
                            Probe probe = probes.remove(payload.get("ack_seq").getAsLong());
                            if (probe != null) {
                                lastAck = System.nanoTime();
                                if (payload.has("server_time"))
                                    clock(payload.get("server_time").getAsString(), probe);
                            }
                        }
                        case "COMMAND" -> command(payload);
                        case "SAFETY" -> mode = "SAFE_HOLD";
                        case "TELEMETRY_ACK" -> { }
                        default -> throw new IllegalStateException("Unexpected " + kind);
                    }
                }
            }
        } catch (Exception error) {
            failure = error;
            welcomed.completeExceptionally(error);
            webSocket.abort();
            throw new CompletionException(error);
        }
        webSocket.request(1);
        return CompletableFuture.completedFuture(null);
    }

    @Override public void onError(WebSocket webSocket, Throwable error) {
        failure = error;
        welcomed.completeExceptionally(error);
    }

    public static void main(String[] args) throws Exception {
        FleetLinkClient client = new FleetLinkClient();
        String token = System.getenv("ROBOT_DEV_TOKEN");
        if (token == null || token.isBlank()) throw new IllegalArgumentException("Set ROBOT_DEV_TOKEN");
        String url = System.getenv().getOrDefault("GATEWAY_URL", "ws://127.0.0.1:8000/v1/link");
        HttpClient.newHttpClient().newWebSocketBuilder().buildAsync(URI.create(url), client).join();
        JsonArray capabilities = new JsonArray();
        for (String capability : List.of("resilience-v1", "commands-v1", "stop-only"))
            capabilities.add(capability);
        JsonObject known = new JsonObject();
        for (var entry : client.outcomes.entrySet()) {
            if (known.size() == 64) break;
            JsonObject result = entry.getValue().getAsJsonObject();
            known.add(result.get("command_id").getAsString(), result.get("status"));
        }
        client.hello = new Probe(Instant.now(), System.nanoTime());
        client.send("HELLO", object("token", token, "capabilities", capabilities,
            "snapshot", object("pose", object("x", 0, "y", 0, "theta", 0),
                               "mode", "SAFE_HOLD", "outcomes", known)));
        client.welcomed.get(5, TimeUnit.SECONDS);
        ScheduledExecutorService timer = Executors.newSingleThreadScheduledExecutor();
        timer.scheduleAtFixedRate(() -> {
            if ((System.nanoTime() - client.lastAck) / 1e9 >= 2.5) client.mode = "SAFE_HOLD";
            client.send("HEARTBEAT", new JsonObject());
            client.send("TELEMETRY", object("pose", object("x", 0, "y", 0, "theta", 0),
                "velocity", 0, "battery", 100, "mode", client.mode, "mission_step", 0));
        }, 0, 1, TimeUnit.SECONDS);
        try {
            Thread.sleep(Long.parseLong(System.getenv().getOrDefault("DURATION_SECONDS", "30")) * 1000);
        } finally {
            timer.shutdownNow();
            client.socket.sendClose(WebSocket.NORMAL_CLOSURE, "Reference run complete").join();
        }
        System.out.println("Java reference completed; unique STOP executions=" + client.executions);
        if (client.failure != null) throw new IllegalStateException("Reference connection failed", client.failure);
    }
}
