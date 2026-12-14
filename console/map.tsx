import React, { useState } from "react";
import { Minus, Plus, Scan, MapPinned } from "lucide-react";
import { type Bot, type Mission, stale } from "./live";
export function SiteMap({
  robots,
  missions,
  selected,
  onSelect,
  now,
}: {
  robots: Bot[];
  missions: Mission[];
  selected: Bot;
  onSelect: (s: string) => void;
  now: number;
}) {
  const [zoom, set] = useState(1);
  const bots = robots.filter(
      (r) => r.site_id === selected.site_id && r.telemetry,
    ),
    paths = missions.filter(
      (m) =>
        m.site_id === selected.site_id &&
        ["RUNNING", "PAUSED", "QUEUED", "DRAFT"].includes(m.status),
    );
  const points = [
    ...paths.flatMap((m) => m.path),
    ...bots.map((r) => [r.telemetry!.pose.x, r.telemetry!.pose.y]),
  ];
  const xs = points.map((p) => p[0]),
    ys = points.map((p) => p[1]);
  const x0 = Math.floor(Math.min(...xs, 0) / 5) * 5,
    y0 = Math.floor(Math.min(...ys, 0) / 5) * 5,
    x1 = Math.ceil(Math.max(...xs, 12) / 5) * 5,
    y1 = Math.ceil(Math.max(...ys, 7) / 5) * 5;
  const s = Math.min(630 / (x1 - x0), 316 / (y1 - y0)) * zoom;
  const center = selected.telemetry?.pose;
  const X = (v: number) =>
      380 + (v - (zoom > 1 && center ? center.x : (x1 + x0) / 2)) * s,
    Y = (v: number) =>
      208 - (v - (zoom > 1 && center ? center.y : (y1 + y0) / 2)) * s;
  const step = Math.pow(10, Math.ceil(Math.log10(22 / s)));
  return (
    <section className="panel map">
      <div className="between">
        <h3>
          <MapPinned /> Site map
        </h3>
        <span>{selected.site_id || "Unassigned"} · metres</span>
      </div>
      <div className="plot">
        <svg
          viewBox="0 0 760 416"
          role="img"
          aria-label="Robot positions and planned paths"
        >
          <defs>
            <pattern
              id="dots"
              x={X(0)}
              y={Y(0)}
              width={s * step}
              height={s * step}
              patternUnits="userSpaceOnUse"
            >
              <path
                d={"M 0 0 H " + s * step + " M 0 0 V " + s * step}
                stroke="#d5e0e6"
                strokeWidth="1.5"
              />
              <circle r="2" fill="#bacdd7" />
            </pattern>
          </defs>
          <rect width="760" height="416" fill="url(#dots)" />
          {Array.from(
            { length: Math.ceil((x1 - x0) / step) + 1 },
            (_, i) => x0 + i * step,
          ).map((x) => (
            <text key={x} x={X(x)} y="398" textAnchor="middle">
              {x}
            </text>
          ))}
          {Array.from(
            { length: Math.ceil((y1 - y0) / step) + 1 },
            (_, i) => y0 + i * step,
          ).map((y) => (
            <text key={y} x="16" y={Y(y) + 4}>
              {y}
            </text>
          ))}
          {paths.map((m) => (
            <g key={m.mission_id} opacity={m.status === "RUNNING" ? 1 : 0.55}>
              <polyline
                points={[
                  ...m.path,
                  ...(m.kind === "PATROL" ? m.path.slice(0, 1) : []),
                ]
                  .map(([x, y]) => X(x) + "," + Y(y))
                  .join(" ")}
                fill="none"
                stroke="#5473bb"
                strokeDasharray="7 6"
                strokeWidth="2.6"
              />
              {m.path.map(([x, y], i) => (
                <g key={i}>
                  <circle
                    cx={X(x)}
                    cy={Y(y)}
                    r="6"
                    stroke="#5473bb"
                    strokeWidth="2.5"
                    fill="white"
                  />
                  <text x={X(x) + 10} y={Y(y) - 10}>
                    W{i + 1}
                  </text>
                </g>
              ))}
            </g>
          ))}
          {bots.map((r) => {
            const p = r.telemetry!.pose,
              active = r === selected,
              old = stale(r, now),
              color = old
                ? "#677382"
                : r.state === "DEGRADED"
                  ? "#c26810"
                  : "#00786c";
            return (
              <g
                key={r.robot_id}
                transform={"translate(" + X(p.x) + " " + Y(p.y) + ")"}
                opacity={old ? 0.45 : 1}
                onClick={() => onSelect(r.robot_id)}
                style={{ cursor: "pointer" }}
              >
                {active && (
                  <circle
                    r="29"
                    fill={color}
                    fillOpacity=".1"
                    stroke={color}
                    strokeOpacity=".55"
                  />
                )}
                <circle r="17" fill={color} stroke="white" strokeWidth="3" />
                <path
                  transform={"rotate(" + (-p.theta * 180) / Math.PI + ")"}
                  d="M10 0 -6 -7 -3 0 -6 7Z"
                  fill="white"
                />
                <text
                  className="label"
                  textAnchor="middle"
                  y={Y(p.y) > 346 ? -29 : 39}
                >
                  {r.robot_id}
                  {old ? " · STALE" : ""}
                </text>
              </g>
            );
          })}
        </svg>
        {!bots.length && (
          <p className="overlay">No position available at this site</p>
        )}
        <div className="zoom">
          {[<Plus />, <Minus />, <Scan />].map((icon, i) => (
            <button
              aria-label={["Zoom in", "Zoom out", "Fit site"][i]}
              key={i}
              onClick={() =>
                set(
                  i === 2
                    ? 1
                    : Math.min(4, Math.max(0.6, zoom * (i ? 0.8 : 1.25))),
                )
              }
            >
              {icon}
            </button>
          ))}
        </div>
      </div>
      <div className="legend">
        <span>
          <i /> Robot heading
        </span>
        <span>
          <em /> Mission path
        </span>
        <span>
          <i className="gray" /> Stale position
        </span>
      </div>
    </section>
  );
}
