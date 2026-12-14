import { test, expect } from "@playwright/test";
import { writeFileSync, mkdirSync } from "node:fs";
const record = process.env.W06_RECORD === "1";
test("three real robots, operator lease, live impairment and recovery", async ({
  browser,
}) => {
  const opts = { width: 1400, height: 1060 };
  const ctx = await browser.newContext({
    viewport: opts,
    ...(record ? { recordVideo: { dir: ".recordings", size: opts } } : {}),
  });
  const page = await ctx.newPage();
  const video = page.video();
  const pause = async (ms: number) => {
    if (record) await page.waitForTimeout(ms);
  };
  const profile = (s: string) => writeFileSync(process.env.W06_PROFILE!, s);
  const caption = async (msg: string) => {
    if (record)
      await page.evaluate((t) => {
        let el =
          document.querySelector("footer") || document.createElement("footer");
        el.style.cssText =
          "position:fixed;bottom:0;left:0;width:100%;background:#102b40;color:white;font:500 21px Segoe UI,sans-serif;padding:17px 5%;z-index:10;border-top:3px solid #22b79b";
        el.textContent = t;
        document.body.append(el);
      }, msg);
  };
  const latency: number[] = [];
  const seen = new Set<string>();
  page.on("websocket", (ws) =>
    ws.on("framereceived", ({ payload }) => {
      if (!ws.url().includes("/v1/console")) return;
      const f = JSON.parse(String(payload));
      for (const b of f.robots) {
        const key = b.robot_id + b.received_at;
        if (b.received_at && !seen.has(key) && b.state === "ONLINE") {
          seen.add(key);
          latency.push(Date.now() - Date.parse(b.received_at));
        }
      }
    }),
  );
  page.on("pageerror", (e) => console.error("browser error", e.message));
  try {
    await page.goto("http://127.0.0.1:15173");
    await page.getByLabel("Operator token").fill(process.env.W06_TOKEN!);
    await page.getByText("Connect to fleet").click();
    const rover = page.getByTestId("Rover-0001");
    const send = page.getByText("Send command");
    await expect(page.locator(".row")).toHaveCount(3);
    await expect(send).toBeDisabled();
    await caption(
      "01    Three connected rovers share one site. Rover-0003 is following a perimeter patrol.",
    );
    await pause(4800);
    await page.screenshot({ path: "test-results/overview.png" });
    await page.getByText("Missions", { exact: true }).click();
    await expect(page.getByText("Harbor perimeter")).toBeVisible();
    await caption(
      "02    The mission board advances when the robot confirms a waypoint.",
    );
    await pause(4500);
    await page.getByText("Fleet", { exact: true }).click();
    await page.getByText("Acquire control").click();
    await expect(send).toBeEnabled();
    await caption(
      "03    The operator holds a 45-second control lease for Rover-0001.",
    );
    await pause(3500);
    await send.click();
    await expect(page.locator(".trail")).toContainText("SUCCEEDED");
    await caption(
      "04    A STOP command succeeds on a clean link. The panel shows the recorded transitions.",
    );
    await pause(4500);
    const skipped = await page.evaluate(
      async (token) =>
        await new Promise<number>((resolve, reject) => {
          const w = new WebSocket("ws://127.0.0.1:15173/v1/console");
          const timer = setTimeout(
            () => reject(Error("slow observer timed out")),
            8000,
          );
          w.onopen = () =>
            w.send(
              JSON.stringify({
                token,
                site_id: "Harbor",
                robot_ids: ["Rover-0002"],
              }),
            );
          let first = 0,
            released = false;
          w.onmessage = ({ data }) => {
            const f = JSON.parse(data);
            if (f.robots.length !== 1 || f.robots[0].robot_id !== "Rover-0002")
              return reject(Error("scope leaked"));
            if (!first) {
              first = f.sequence;
              setTimeout(() => {
                released = true;
                w.send(JSON.stringify({ ack: first }));
              }, 2300);
            } else {
              clearTimeout(timer);
              w.close();
              if (!released) return reject(Error("unbounded delivery"));
              resolve(f.sequence - first - 1);
            }
          };
        }),
      process.env.W06_TOKEN!,
    );
    expect(skipped).toBeGreaterThan(0);
    profile("delay");
    await caption(
      "05    Applying 450 ms of delay in each direction on Rover-0001. Watch its RTT rise.",
    );
    await expect(rover).toContainText("DEGRADED", { timeout: 18000 });
    await pause(3000);
    await page.getByLabel("TTL (ms)").fill("150");
    await caption(
      "06    A 150 ms lifetime is shorter than the one-way delay. This command should expire.",
    );
    await pause(3200);
    await send.click();
    await expect(page.locator(".trail")).toContainText("EXPIRED");
    const alert = page
      .locator(".event")
      .filter({ hasText: "Command expired" })
      .first();
    await expect(alert).toBeVisible();
    await caption(
      "07    The command expired. A critical alert has reached the operator.",
    );
    await pause(4400);
    await alert.getByText("Acknowledge").click();
    await expect(alert).toContainText("Seen by reviewer");
    await caption(
      "08    Acknowledgement records the operator and time. The network is still degraded.",
    );
    await pause(3500);
    profile("clean");
    await expect(rover).toContainText("ONLINE", { timeout: 22000 });
    await caption(
      "09    The delay is cleared. Next, the relay will interrupt only Rover-0001.",
    );
    await pause(3000);
    const start = Date.now();
    profile("blackout");
    await page.waitForFunction(
      () =>
        document
          .querySelector('[data-testid="Rover-0001"]')
          ?.textContent?.includes("Stale"),
      undefined,
      { timeout: 3000, polling: 25 },
    );
    await expect(send).toBeDisabled();
    const staleMs = Date.now() - start;
    expect(staleMs).toBeLessThanOrEqual(3000);
    await expect(rover).toContainText("OFFLINE");
    await expect(page.getByTestId("Rover-0002")).toContainText("ONLINE");
    await caption(
      "10    Blackout. The last position fades and commands are disabled. The other rovers stay online.",
    );
    await page.screenshot({ path: "test-results/blackout.png" });
    await pause(5500);
    profile("clean");
    await expect(rover).toContainText("ONLINE", { timeout: 18000 });
    await expect(rover).not.toContainText("Stale", { timeout: 15000 });
    await caption(
      "11    The connection has recovered. Fresh telemetry restores the position on the map.",
    );
    await pause(4500);
    await page.getByText("Robot details").click();
    await expect(page.getByText("Recent commands")).toBeVisible();
    await caption(
      "12    Robot details show live telemetry and the command outcomes from this run.",
    );
    await pause(3900);
    await page.getByRole("button", { name: /Alerts/ }).click();
    await caption(
      "13    The event list preserves both the expiry and its acknowledgement.",
    );
    await pause(4000);
    latency.sort((a, b) => a - b);
    expect(latency.length).toBeGreaterThan(20);
    const report = {
      onlineSamples: latency.length,
      p50_ms: latency[Math.floor(latency.length * 0.5)],
      p95_ms: latency[Math.floor(latency.length * 0.95)],
      skippedFrames: skipped,
      staleAndDisabled_ms: staleMs,
    };
    console.log(JSON.stringify(report));
    mkdirSync("test-results", { recursive: true });
    writeFileSync(
      "test-results/measurements.json",
      JSON.stringify(report, null, 2),
    );
  } catch (e) {
    console.log((await page.locator("body").innerText()).slice(0, 1400));
    await page.screenshot({ path: "test-results/failure.png" });
    throw e;
  } finally {
    profile("clean");
    await ctx.close();
  }
  if (video) await video.saveAs(".recordings/demo.webm");
});
