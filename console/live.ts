import { useState, useEffect, useRef } from "react";
export type Bot = {
  lease?: { holder: string; expires_at: string };
  robot_id: string;
  platform: string;
  site_id?: string;
  capabilities: string[];
  state: "OFFLINE" | "DEGRADED" | "ONLINE";
  rtt: number | null;
  link_at_risk?: boolean;
  battery: number | null;
  sent_at: string | null;
  received_at: string | null;
  telemetry?: {
    velocity: number;
    mode: string;
    pose: { x: number; y: number; theta: number };
    replayed: boolean;
  };
};
export type Mission = {
  mission_id: string;
  site_id: string;
  name: string;
  robot_id?: string;
  kind: string;
  status: string;
  current_step: number;
  completed_cycles: number;
  path: number[][];
  version: number;
};
export type Entry = {
  event_id: string;
  event_type: string;
  robot_id: string;
  captured_at: string;
  acknowledged_by: string | null;
  payload: { kind?: string; severity?: string; rule_id?: string };
};
export type Cmd = {
  command_id: string;
  issued_at: string;
  robot_id: string;
  command: string;
  state: string;
  trail: string[];
};
export type Frame = {
  sequence: number;
  server_ms: number;
  robots: Bot[];
  missions: Mission[];
  events: Entry[];
  commands: Cmd[];
  operator: string;
  control: boolean;
};
export type Sample = { at: string; velocity: number; battery: number };
export async function api(
  token: string,
  path: string,
  method = "GET",
  body?: unknown,
) {
  const res = await fetch("/v1/" + path, {
    method,
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.error?.message || "Request failed");
  return data;
}
export function useLive(token: string, site: string) {
  const [frame, setFrame] = useState<Frame>(),
    [online, setOnline] = useState(false),
    [error, setError] = useState(""),
    [now, tick] = useState(Date.now());
  const offset = useRef(0);
  const sites = useRef(new Set<string>()),
    samples = useRef(new Map<string, Sample[]>()),
    scope = useRef(site);
  scope.current = site;
  useEffect(() => {
    if (!token) return;
    let frameClock: number | undefined;
    let disposed = false,
      retry: number,
      ws: WebSocket,
      last = 0;
    const timer = window.setInterval(() => {
      tick(Date.now() + offset.current);
      if (last && Date.now() - last > 2500) setOnline(false);
    }, 100);
    function connect() {
      ws = new WebSocket(
        (location.protocol === "https:" ? "wss:" : "ws:") +
          "//" +
          location.host +
          "/v1/console",
      );
      ws.onopen = () =>
        ws.send(
          JSON.stringify({
            token,
            control: true,
            site_id: scope.current || null,
          }),
        );
      ws.onmessage = (e) => {
        if (disposed) return;
        const f: Frame = JSON.parse(e.data);
        last = Date.now();
        // Keep delayed frames from resetting the clock after a background pause.
        offset.current =
          frameClock === undefined
            ? f.server_ms - last
            : Math.max(frameClock, f.server_ms - last);
        frameClock = offset.current;
        for (const r of f.robots) {
          if (r.site_id) sites.current.add(r.site_id);
          if (r.sent_at && r.telemetry && r.battery != null) {
            const list = samples.current.get(r.robot_id) || [];
            if (list.at(-1)?.at !== r.sent_at)
              list.push({
                at: r.sent_at,
                velocity: r.telemetry.velocity,
                battery: r.battery,
              });
            samples.current.set(r.robot_id, list.slice(-150));
          }
        }
        setFrame(f);
        setOnline(true);
        setError("");
        tick(last + offset.current);
        ws.send(
          JSON.stringify({
            ack: f.sequence,
            subscribe: { site_id: scope.current || null },
          }),
        );
      };
      ws.onclose = (e) => {
        if (disposed) return;
        setOnline(false);
        setError(e.reason || "Connection lost. Retrying…");
        if (e.code !== 1008) retry = window.setTimeout(connect, 1500);
      };
    }
    connect();
    return () => {
      disposed = true;
      clearInterval(timer);
      clearTimeout(retry);
      ws.close();
    };
  }, [token]);
  return {
    frame,
    online,
    error,
    now,
    sites: [...sites.current],
    samples: samples.current,
  };
}
export const age = (r: Bot, now: number) =>
  r.sent_at
    ? Math.max(
        0,
        now - Date.parse(r.sent_at),
        r.received_at ? now - Date.parse(r.received_at) : 0,
      )
    : Infinity;
export const stale = (r: Bot, now: number) =>
  age(r, now) >= 2500 || !!r.telemetry?.replayed || r.state === "OFFLINE";
export const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-GB", { hour12: false });
export const pretty = (s: string) =>
  s
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^./, (x) => x.toUpperCase());
