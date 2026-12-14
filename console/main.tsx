import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import {
  RadioTower,
  LayoutGrid,
  Route,
  Bell,
  LogOut,
  ChevronRight,
  Activity,
  MapPin,
  Radio,
} from "lucide-react";
import { useLive, pretty, clock } from "./live";
import { Control, Alerts, Board, Detail, Badge, Age } from "./panels";
import { SiteMap } from "./map";
import "./style.css";
function Brand() {
  return (
    <strong className="brand">
      <RadioTower />
      FleetLink
    </strong>
  );
}
function App() {
  const [token, set] = useState("");
  if (!token)
    return (
      <div className="login">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            set(String(new FormData(e.currentTarget).get("token")).trim());
          }}
        >
          <Brand />
          <h1>Operator sign in</h1>
          <label>
            Operator token
            <input name="token" required type="password" autoComplete="off" />
          </label>
          <button className="primary">Connect to fleet</button>
        </form>
      </div>
    );
  return <Dashboard token={token} leave={() => set("")} />;
}
function Dashboard({ token, leave }: { token: string; leave: () => void }) {
  const [site, filter] = useState(""),
    [selected, select] = useState(""),
    [tab, show] = useState("Fleet");
  const { frame, online, error, now, samples, sites } = useLive(token, site);
  const robots = (frame?.robots || [])
    .filter((r) => !site || r.site_id === site)
    .sort((a, b) => a.robot_id.localeCompare(b.robot_id));
  const r = robots.find((b) => b.robot_id === selected) || robots[0];
  const commands =
    frame?.commands.filter((c) => c.robot_id === r?.robot_id) || [];
  const events = frame?.events || [],
    alerts = events.filter((e) => e.event_type === "ALERT"),
    count = alerts.filter((e) => !e.acknowledged_by).length;
  const inbox = <Alerts events={alerts} token={token} />;
  return (
    <>
      <header>
        <Brand />
        <nav>
          {["Fleet", "Missions", "Alerts"].map((n, i) => (
            <button
              key={n}
              className={tab === n || (!i && tab === "Detail") ? "active" : ""}
              onClick={() => show(n)}
            >
              {[<LayoutGrid />, <Route />, <Bell />][i]}
              {n}
              {i === 2 && count > 0 && <b>{count}</b>}
            </button>
          ))}
        </nav>
        <span className={"stream " + (online ? "" : "down")}>
          <Radio />
          {online ? "Live" : "Disconnected"}
        </span>
        <button aria-label="Sign out" onClick={leave}>
          {frame?.operator}
          <LogOut />
        </button>
      </header>
      <main>
        <div className="between title">
          <h1>
            {tab === "Fleet"
              ? "Fleet overview"
              : tab === "Detail"
                ? r?.robot_id
                : tab}
          </h1>
          <div className="filter">
            <MapPin />
            <select
              aria-label="Site"
              value={site}
              onChange={(e) => {
                filter(e.target.value);
                select("");
              }}
            >
              <option value="">All sites</option>
              {sites.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </div>
        </div>
        {!online && (
          <p role="alert" className="warning">
            {error || "Waiting for a fresh gateway snapshot"} · Controls
            unavailable
          </p>
        )}
        {tab === "Alerts" ? (
          <>
            {inbox}
            <section className="panel">
              <h3>Recent events</h3>
              {events
                .filter((e) => e.event_type !== "ALERT")
                .map((e) => (
                  <div className="event" key={e.event_id}>
                    {clock(e.captured_at)} <b>{e.robot_id}</b>{" "}
                    {pretty(e.event_type)}
                  </div>
                ))}
            </section>
          </>
        ) : tab === "Missions" ? (
          <Board list={frame?.missions || []} token={token} online={online} />
        ) : !r ? (
          <p className="empty">Waiting for robots at this site</p>
        ) : (
          <>
            <div className="stats">
              <b>{robots.length} robots</b>
              {["ONLINE", "DEGRADED", "OFFLINE"].map((k) => (
                <span key={k} className={k}>
                  <i />
                  {robots.filter((r) => r.state === k).length} {pretty(k)}
                </span>
              ))}
            </div>
            <div className="layout">
              <div>
                {tab === "Detail" ? (
                  <Detail
                    bot={r}
                    commands={commands}
                    samples={samples.get(r.robot_id) || []}
                  />
                ) : (
                  <SiteMap
                    robots={robots}
                    missions={frame?.missions || []}
                    selected={r}
                    now={now}
                    onSelect={select}
                  />
                )}
                {inbox}
              </div>
              <aside>
                <section className="panel roster">
                  <div className="between">
                    <h3>Robots</h3>
                    <button
                      className="link"
                      onClick={() =>
                        show(tab === "Detail" ? "Fleet" : "Detail")
                      }
                    >
                      <Activity />
                      {tab === "Detail" ? "View map" : "Robot details"}
                      <ChevronRight />
                    </button>
                  </div>
                  <div className="rows">
                    {robots.map((b) => (
                      <button
                        data-testid={b.robot_id}
                        key={b.robot_id}
                        onClick={() => select(b.robot_id)}
                        className={"row " + (r === b ? "selected" : "")}
                      >
                        <div className="between">
                          <b>{b.robot_id}</b>
                          <Badge bot={b} now={now} />
                        </div>
                        <div className="between metrics">
                          <span>
                            {b.battery == null
                              ? "—"
                              : Math.round(b.battery) + "%"}{" "}
                            battery
                          </span>
                          <span>
                            {b.rtt === null ? "—" : Math.round(b.rtt) + " ms"}{" "}
                            RTT
                          </span>
                          <Age bot={b} now={now} />
                        </div>
                      </button>
                    ))}
                  </div>
                </section>
                <Control
                  key={r.robot_id}
                  bot={r}
                  token={token}
                  now={now}
                  online={online && !!frame?.control}
                  latest={commands[0]}
                  operator={frame?.operator}
                />
              </aside>
            </div>
          </>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
