// Run only against a disposable local FleetLink Compose project.
// The footer describes the live test. All console states come from the gateway.
const { chromium, expect } = require("@playwright/test");
const { readFileSync, mkdirSync, writeFileSync } = require("node:fs");
const { join } = require("node:path");
const root = join(__dirname, "..");
const dir = join(__dirname, ".recordings", "release");
const proxy = "http://127.0.0.1:18475/proxies/rovers";
const fleet = "http://127.0.0.1:18806/v1/robots";
async function request(url, method = "GET", body) {
  const res = await fetch(url, {
    method,
    redirect: "error",
    signal: AbortSignal.timeout(4000),
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw Error(method + " " + url + " returned " + res.status);
  return res.status === 204 ? null : res.json();
}
async function record() {
  if (!process.argv.includes("--disposable-stack"))
    throw Error(
      "This cuts all three simulator links. Use --disposable-stack only on an isolated demo.",
    );
  const initial = await request(proxy);
  expect(initial.enabled).toBe(true);
  expect(initial.upstream).toBe("api:8000");
  expect(initial.toxics).toHaveLength(0);
  const start = await request(fleet);
  expect(start.map((r) => r.robot_id).sort()).toEqual([
    "Rover-0001",
    "Rover-0002",
    "Rover-0003",
  ]);
  const token = readFileSync(join(root, ".env.compose"), "utf8").match(
    /^OPERATOR_TOKEN=(\S+)$/m,
  )?.[1];
  if (!token) throw Error("Use scripts/bootstrap.py before starting the stack");
  mkdirSync(dir, { recursive: true });
  const browser = await chromium.launch({
    headless: !process.argv.includes("--live"),
  });
  const viewport = { width: 1440, height: 1040 };
  const ctx = await browser.newContext({
    viewport,
    recordVideo: { dir, size: viewport },
  });
  const page = await ctx.newPage(),
    video = page.video();
  const pause = (ms) => page.waitForTimeout(ms);
  const t0 = Date.now(),
    events = [],
    added = new Set();
  let cut = false;
  const caption = async (label, text) => {
    const at = +((Date.now() - t0) / 1000).toFixed(2);
    console.log(at, label);
    events.push({ at, label });
    await page.evaluate(
      ({ label, text }) => {
        let f = document.getElementById("demo-caption");
        if (!f) {
          f = document.createElement("footer");
          f.id = "demo-caption";
          f.style.cssText =
            "position:fixed;inset:auto 0 0;z-index:30;background:#102b40;color:white;padding:17px 4%;font:500 22px Segoe UI,sans-serif;border-top:4px solid #32dbba";
          document.body.appendChild(f);
        }
        const stage = document.createElement("strong");
        stage.style.cssText =
          "display:block;color:#6ef3d4;letter-spacing:1.6px;font-size:16px;margin-bottom:6px";
        stage.textContent = label;
        f.replaceChildren(stage, text);
      },
      { label, text },
    );
  };
  const clearLatency = async () => {
    for (const name of added) {
      await request(proxy + "/toxics/" + name, "DELETE");
      added.delete(name);
    }
  };
  const restore = async () => {
    if (cut) {
      await request(proxy, "POST", { enabled: true });
      cut = false;
    }
  };
  try {
    await page.goto("http://127.0.0.1:15173");
    await page.getByLabel("Operator token").fill(token);
    await page.getByText("Connect to fleet").click();
    const rover = page.getByTestId("Rover-0001"),
      send = page.getByText("Send command");
    const status = (state) =>
      expect(page.locator(".row").filter({ hasText: state })).toHaveCount(3, {
        timeout: 15000,
      });
    await status("ONLINE");
    await page.getByLabel("Zoom in").click();
    await page.getByLabel("Zoom in").click();
    await page.mouse.move(20, 100);
    await page.screenshot({ path: join(dir, "online.png") });
    await caption(
      "01    FLEETLINK  /  V1.0.0",
      "Three simulated rovers are online. The operator needs a lease to send a command.",
    );
    await pause(4200);
    await page.getByText("Acquire control").click();
    await expect(send).toBeEnabled();
    await send.click();
    await expect(page.locator(".trail")).toContainText("SUCCEEDED");
    await caption(
      "02    CLEAN LINK",
      "Rover-0001 confirms STOP. Its command history shows the result.",
    );
    await pause(4500);
    for (const stream of ["upstream", "downstream"]) {
      const name = "release_" + stream;
      await request(proxy + "/toxics", "POST", {
        name,
        type: "latency",
        stream,
        attributes: { latency: 300, jitter: 0 },
      });
      added.add(name);
    }
    await caption(
      "03    DELAY",
      "Toxiproxy adds 300 ms in each direction. Watch the round-trip time rise.",
    );
    await page.getByLabel("TTL (ms)").fill("100");
    await pause(3600);
    await send.click();
    await expect(page.locator(".trail")).toContainText("EXPIRED");
    await caption(
      "04    DEADLINE",
      "The second STOP expires. Its 100 ms lifetime is shorter than the one-way delay.",
    );
    await pause(4600);
    await expect(rover).toContainText("DEGRADED", { timeout: 13000 });
    await caption(
      "05    DEGRADED",
      "Repeated slow heartbeats change the link state while samples are still arriving.",
    );
    await pause(4400);
    await clearLatency();
    cut = true;
    await request(proxy, "POST", { enabled: false });
    await status("OFFLINE");
    await expect(send).toBeDisabled();
    await caption(
      "06    BLACKOUT",
      "The shared relay is down. All three rovers are offline and commands are disabled.",
    );
    await pause(3400);
    await page.locator(".control").screenshot({ path: join(dir, "panel.png") });
    await page.screenshot({ path: join(dir, "offline.png") });
    await pause(1800);
    await restore();
    await caption(
      "07    RECONNECT",
      "The relay is back. Each rover can resume its session and replay buffered samples.",
    );
    await status("ONLINE");
    await pause(2300);
    await expect(page.locator(".row").filter({ hasText: "STALE" })).toHaveCount(
      0,
      { timeout: 18000 },
    );
    const after = await request(fleet);
    const resumed = start.map((b) => {
      const r = after.find((x) => x.robot_id === b.robot_id);
      expect(r.session_id === b.session_id).toBe(true);
      expect(r.link.resumptions).toBeGreaterThan(b.link.resumptions);
      expect(r.link.last_sample_seq).toBeGreaterThan(b.link.last_sample_seq);
      return {
        rover: r.robot_id,
        resumed: true,
        replayed: r.link.replayed_samples - b.link.replayed_samples,
      };
    });
    await caption(
      "08    RECOVERY",
      "The API confirms three matching session IDs. All three rovers have fresh telemetry again.",
    );
    await pause(5200);
    const release = page.getByText("Release", { exact: true });
    if ((await release.isVisible()) && (await release.isEnabled()))
      await release.click();
    writeFileSync(
      join(dir, "evidence.json"),
      JSON.stringify({ events, resumed }, null, 2) + "\n",
    );
  } finally {
    try {
      await restore();
      await clearLatency();
    } finally {
      await ctx.close();
      await video.saveAs(join(dir, "demo.webm"));
      await video.delete();
      await browser.close();
    }
  }
}
record().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
