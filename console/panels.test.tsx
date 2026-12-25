import React from "react";
import {
  render,
  screen,
  cleanup,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { it, expect, afterEach, vi } from "vitest";
import { Age, Badge, Control } from "./panels";
import { type Bot } from "./live";
const now = Date.now();
const bot: Bot = {
  robot_id: "unit",
  state: "ONLINE",
  sent_at: new Date(now).toISOString(),
  received_at: null,
  capabilities: ["commands-v1"],
  battery: 80,
  rtt: 15,
  platform: "rover",
  telemetry: {
    velocity: 0,
    mode: "STOPPED",
    pose: { x: 2, y: 4, theta: 0 },
    replayed: false,
  },
};
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it.each(["DEGRADED", "OFFLINE", "ONLINE"] as const)(
  "labels %s without color",
  (state) => {
    render(<Badge bot={{ ...bot, state }} now={now} />);
    expect(screen.getByText(state)).toBeTruthy();
  },
);
it("ages without another telemetry frame and marks the threshold", () => {
  const { rerender } = render(<Age bot={bot} now={now + 200} />);
  expect(screen.getByText("0.2 s ago")).toBeTruthy();
  rerender(<Age bot={bot} now={now + 2500} />);
  expect(screen.getByText("Stale · 2.5 s ago")).toBeTruthy();
});
it("gates commands on lease, expiry, replay, connectivity and freshness", async () => {
  const panel = (r = bot, ms = 0, online = true) => (
    <Control token="test" bot={r} now={now + ms} online={online} />
  );
  const { rerender } = render(panel());
  const send = () => screen.getByText("Send command") as HTMLButtonElement;
  expect(send().disabled).toBe(true);
  const fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ expires_at: new Date(now + 10000).toISOString() }),
  });
  vi.stubGlobal("fetch", fetch);
  fireEvent.click(screen.getByText("Acquire control"));
  await waitFor(() => expect(send().disabled).toBe(false));
  fireEvent.change(screen.getByLabelText("Command"), {
    target: { value: "MOVE_TO" },
  });
  vi.spyOn(window, "confirm").mockReturnValue(false);
  fireEvent.click(send());
  expect(window.confirm).toHaveBeenCalledOnce();
  expect(fetch).toHaveBeenCalledOnce();
  rerender(panel({ ...bot, state: "OFFLINE" }));
  expect(send().disabled).toBe(true);
  rerender(panel({ ...bot, telemetry: { ...bot.telemetry!, replayed: true } }));
  expect(send().disabled).toBe(true);
  rerender(panel(bot, 2500));
  expect(send().disabled).toBe(true);
  rerender(
    panel({ ...bot, sent_at: new Date(now + 10000).toISOString() }, 10000),
  );
  expect(send().disabled).toBe(true);
  rerender(panel(bot, 0, false));
  expect(send().disabled).toBe(true);
});
it("shows risk as advice without changing command eligibility", () => {
  const atRisk = { ...bot, link_at_risk: true };
  const { rerender } = render(
    <>
      <Badge bot={atRisk} now={now} />
      <Control token="test" bot={atRisk} now={now} online={true} />
    </>,
  );
  expect(screen.getByText("LINK AT RISK")).toBeTruthy();
  expect(
    (screen.getByText("Acquire control") as HTMLButtonElement).disabled,
  ).toBe(false);
  rerender(<Badge bot={{ ...atRisk, state: "OFFLINE" }} now={now} />);
  expect(screen.queryByText("LINK AT RISK")).toBeNull();
});
