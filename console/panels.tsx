import React, { useState, useEffect } from "react";
import {
  LockKeyhole,
  UnlockKeyhole,
  ArrowUpRight,
  Navigation,
  Square,
  Check,
  TriangleAlert,
  MapPin,
  Activity,
} from "lucide-react";
import {
  api,
  age,
  stale,
  clock,
  pretty,
  type Bot,
  type Cmd,
  type Entry,
  type Mission,
  type Sample,
} from "./live";
export function Badge({ bot, now }: { bot: Bot; now: number }) {
  const old = stale(bot, now);
  return (
    <span className="link-badges">
      <span className={"badge " + bot.state + (old ? " old" : "")}>
        <i />
        {bot.state}
        {old && bot.state !== "OFFLINE" ? " · STALE" : ""}
      </span>
      {bot.link_at_risk && bot.state !== "OFFLINE" && (
        <span
          className="badge DEGRADED"
          title="Possible disconnect within 10 seconds. Advisory only."
        >
          LINK AT RISK
        </span>
      )}
    </span>
  );
}
export function Age({ bot, now }: { bot: Bot; now: number }) {
  const ms = age(bot, now);
  return (
    <span className={stale(bot, now) ? "danger" : ""}>
      {!Number.isFinite(ms)
        ? "No pose"
        : (stale(bot, now) ? "Stale · " : "") +
          (ms / 1000).toFixed(1) +
          " s ago"}
    </span>
  );
}
export function Control({
  bot,
  now,
  online,
  token,
  latest,
  operator,
}: {
  bot: Bot;
  now: number;
  online: boolean;
  token: string;
  latest?: Cmd;
  operator?: string;
}) {
  const [lease, setLease] = useState(0),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [kind, setKind] = useState("STOP"),
    [ttl, setTtl] = useState(5000),
    [x, setX] = useState(6),
    [y, setY] = useState(4);
  const blocked =
    !online || stale(bot, now) || !bot.capabilities.includes("commands-v1");
  const deadline =
    bot.lease && bot.lease.holder === operator
      ? Date.parse(bot.lease.expires_at)
      : lease;
  const held =
    deadline > now && online && (!bot.lease || bot.lease.holder === operator);
  useEffect(() => {
    if (!online) setLease(0);
  }, [online]);
  const path = "robots/" + bot.robot_id;
  async function act(action: string) {
    setBusy(true);
    setError("");
    try {
      if (action === "release") {
        await api(token, path + "/lease", "DELETE");
        setLease(0);
      } else if (action === "claim") {
        const v = await api(token, path + "/lease", "POST", {
          ttl_seconds: 45,
        });
        setLease(Date.parse(v.expires_at));
      } else {
        const before = performance.now();
        if (
          kind !== "STOP" &&
          !window.confirm(
            "Confirm " +
              kind +
              " for " +
              bot.robot_id +
              (kind === "MOVE_TO" ? " to (" + x + ", " + y + ")" : "") +
              "?",
          )
        )
          return;
        const checkedAt = now + performance.now() - before;
        if (checkedAt >= deadline || stale(bot, checkedAt) || !online)
          throw Error("Refresh the link and lease before sending.");
        await api(token, path + "/commands", "POST", {
          command: kind,
          ttl_ms: ttl,
          idempotency_key: crypto.randomUUID(),
          ...(kind === "MOVE_TO" ? { target: { x, y } } : {}),
        });
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel control">
      <div className="between">
        <h3>Command panel</h3>
        <span className="mono">{bot.robot_id}</span>
      </div>
      <div className="between lease">
        <span>
          {held ? <UnlockKeyhole /> : <LockKeyhole />}
          {held
            ? "Control held · " + Math.ceil((deadline - now) / 1000) + " s"
            : "Control required"}
        </span>
        <button
          className="sub"
          disabled={busy || (!held && blocked)}
          onClick={() => act(held ? "release" : "claim")}
        >
          {held ? "Release" : "Acquire control"}
        </button>
      </div>
      <div className="inputs">
        <label>
          Command
          <select
            aria-label="Command"
            value={kind}
            disabled={blocked || !held}
            onChange={(e) => setKind(e.target.value)}
          >
            <option>STOP</option>
            {!bot.capabilities.includes("stop-only") && (
              <>
                <option>MOVE_TO</option>
                <option>DOCK</option>
              </>
            )}
          </select>
        </label>
        <label>
          TTL (ms)
          <input
            aria-label="TTL (ms)"
            disabled={blocked || !held}
            type="number"
            min="10"
            max="60000"
            value={ttl}
            onChange={(e) => setTtl(+e.target.value)}
          />
        </label>
        {kind === "MOVE_TO" && (
          <>
            <label>
              X (m)
              <input
                type="number"
                value={x}
                onChange={(e) => setX(+e.target.value)}
              />
            </label>
            <label>
              Y (m)
              <input
                type="number"
                value={y}
                onChange={(e) => setY(+e.target.value)}
              />
            </label>
          </>
        )}
      </div>
      <button
        className="primary send"
        disabled={
          busy ||
          blocked ||
          !held ||
          ttl < 10 ||
          ttl > 60000 ||
          !Number.isInteger(ttl)
        }
        onClick={() => act("send")}
      >
        {kind === "STOP" ? <Square /> : <Navigation />}Send command
      </button>
      {blocked && (
        <p className="danger">
          Controls unavailable ·{" "}
          {!online
            ? "stream disconnected"
            : stale(bot, now)
              ? "no fresh position"
              : "unsupported robot"}
        </p>
      )}
      {error && (
        <p role="alert" className="danger">
          {error}
        </p>
      )}
      {latest && (
        <div className="trail">
          <b>{latest.command}</b> {latest.trail.join(" → ") || latest.state}
        </div>
      )}
    </section>
  );
}
export function Alerts({ events, token }: { events: Entry[]; token: string }) {
  const [err, set] = useState("");
  return (
    <section className="panel events">
      <div className="between">
        <h3>Alert inbox</h3>
        <span className="mono">
          {events.filter((e) => !e.acknowledged_by).length} open
        </span>
      </div>
      {err && <p className="danger">{err}</p>}
      {!events.length && (
        <p className="empty">
          <Check /> No alerts in the latest events
        </p>
      )}
      {events.map((e) => (
        <div className="event" key={e.event_id}>
          <TriangleAlert className={e.payload.severity} />
          <div>
            <b>{pretty(e.payload.kind || e.event_type)}</b>
            <small>
              {e.robot_id} · {clock(e.captured_at)} · {e.payload.severity}
            </small>
          </div>
          {e.acknowledged_by ? (
            <small>Seen by {e.acknowledged_by}</small>
          ) : (
            <button
              className="sub"
              onClick={() =>
                api(token, "events/" + e.event_id + "/acknowledge", "POST")
                  .then(() => set(""))
                  .catch((e) => set(e.message))
              }
            >
              Acknowledge
            </button>
          )}
        </div>
      ))}
    </section>
  );
}
export function Board({
  list,
  token,
  online,
}: {
  list: Mission[];
  token: string;
  online: boolean;
}) {
  const [error, set] = useState("");
  return (
    <section className="panel">
      <h3>Mission board</h3>
      {error && <p role="alert">{error}</p>}
      {!list.length && <p>No missions in this view.</p>}
      {list.map((m) => (
        <div className="mission" key={m.mission_id}>
          <MapPin />
          <div>
            <b>{m.name}</b>
            <small>
              {m.site_id} · {m.robot_id || "Unassigned"} · {m.kind}
            </small>
          </div>
          <div>
            {m.status}
            <small>
              {m.current_step} / {m.path.length} steps · {m.completed_cycles}{" "}
              cycles
            </small>
          </div>
          {(
            {
              DRAFT: ["queue", "cancel"],
              RUNNING: ["pause", "cancel"],
              PAUSED: ["resume", "cancel"],
              QUEUED: ["cancel"],
            } as Record<string, string[]>
          )[m.status]?.map((a) => (
            <button
              className="sub"
              key={a}
              disabled={!online}
              onClick={() => {
                if (confirm(pretty(a) + " " + m.name + "?"))
                  api(token, "missions/" + m.mission_id + "/" + a, "POST", {
                    version: m.version,
                  })
                    .then(() => set(""))
                    .catch((e) => set(e.message));
              }}
            >
              {pretty(a)}
            </button>
          ))}
        </div>
      ))}
    </section>
  );
}
export function Detail({
  bot,
  commands,
  samples,
}: {
  bot: Bot;
  commands: Cmd[];
  samples: Sample[];
}) {
  return (
    <section className="panel">
      <h3>
        <Activity /> {bot.robot_id} telemetry
      </h3>
      {(["velocity", "battery"] as const).map((k) => {
        const v = samples.map((s) => s[k]),
          min = Math.min(...v),
          max = Math.max(...v);
        return (
          <div className="chart" key={k}>
            <div className="between">
              <b>{pretty(k)}</b>
              <span>
                {v.at(-1)?.toFixed(2) ?? "—"} {k === "battery" ? "%" : "m/s"}
              </span>
            </div>
            {v.length > 1 ? (
              <>
                <svg viewBox="0 0 600 80" preserveAspectRatio="none">
                  <polyline
                    fill="none"
                    stroke="#008676"
                    strokeWidth="2"
                    points={v
                      .map((n, i) =>
                        [
                          (600 * i) / (v.length - 1),
                          73 - (65 * (n - min)) / (max - min || 1),
                        ].join(","),
                      )
                      .join(" ")}
                  />
                </svg>
                <small>
                  {clock(samples[0].at)} – {clock(samples.at(-1)!.at)} · range{" "}
                  {min.toFixed(2)} to {max.toFixed(2)}
                </small>
              </>
            ) : (
              <p>Waiting for samples</p>
            )}
          </div>
        );
      })}
      <h3>Recent commands</h3>
      {!commands.length && <p>No recent commands.</p>}
      {commands.map((c) => (
        <div className="event" key={c.command_id}>
          <ArrowUpRight />
          {clock(c.issued_at)} <b>{c.command}</b>
          <span>{c.trail.join(" → ") || c.state}</span>
        </div>
      ))}
    </section>
  );
}
