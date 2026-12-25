// Run via scripts.verify_console --risk-demo. The banner annotates the live UI.
// Only the relay is controlled here. State, warnings and metrics come from the API.
const { chromium, expect } = require("@playwright/test");
const { writeFileSync, mkdirSync } = require("node:fs");

async function record() {
  const browser = await chromium.launch();
  const viewport = { width: 1440, height: 1080 };
  const dir = ".recordings";
  mkdirSync(dir, { recursive: true });
  const ctx = await browser.newContext({
    viewport, recordVideo: { dir, size: viewport },
  });
  const page = await ctx.newPage();
  const video = page.video();
  const started = Date.now();
  const at = () => +((Date.now() - started) / 1000).toFixed(2);
  const pause = (ms) => page.waitForTimeout(ms);
  const link = (mode) => writeFileSync(process.env.W06_PROFILE, mode);
  const captions = [];
  const caption = async (label, text) => {
    captions.push({ time: at(), label, text });
    await page.evaluate(({ label, text }) => {
      document.getElementById("stage").textContent = label;
      document.getElementById("explain").textContent = text;
    }, { label, text });
  };
  const evidence = {};
  let last = "", timer;
  page.on("websocket", (socket) => {
    if (!socket.url().includes("/v1/console")) return;
    socket.on("framereceived", ({ payload }) => {
      const bot = JSON.parse(String(payload)).robots.find(r => r.robot_id === "Rover-0001");
      if (!bot) return;
      const state = bot.state + (bot.link_at_risk ? " + risk" : "");
      if (state !== last) {
        console.log(at(), state);
        last = state;
      }
    });
  });
  try {
    await page.goto("http://127.0.0.1:15173");
    await page.getByLabel("Operator token").fill(process.env.W06_TOKEN);
    await page.getByText("Connect to fleet").click();
    await expect(page.locator(".row")).toHaveCount(3);
    const rover = page.getByTestId("Rover-0001");
    const send = page.getByText("Send command");
    await expect(rover).toContainText("ONLINE");
    await page.evaluate(() => {
      const f = document.createElement("footer");
      f.style.cssText = "position:fixed;inset:auto 0 0;background:#102b40;color:white;font:500 22px Segoe UI,sans-serif;padding:22px 4%;z-index:20;border-top:4px solid #2ad8b2;display:flex;justify-content:space-between;align-items:center;gap:25px";
      f.innerHTML = '<div><div id="stage" style="letter-spacing:1.9px;color:#72ebcf;font-size:16px;font-weight:700;margin-bottom:8px"></div><div id="explain"></div></div><div style="border-left:1px solid #4a6170;min-width:230px;padding-left:24px"><strong style="font:600 16px Segoe UI;color:#99b6c2">Live /metrics</strong><div id="gauges" style="font-size:19px;margin-top:5px"></div></div>';
      document.body.appendChild(f);
    });
    const readMetrics = async () => {
      const raw = await (await ctx.request.get(process.env.FLEET_API + "/metrics")).text();
      const value = (key) => +raw.split("\n").find(x => x.startsWith(key + " "))?.split(" ")[1] || 0;
      const online = value('fleetlink_robots{state="ONLINE"}');
      const offline = value('fleetlink_robots{state="OFFLINE"}');
      evidence.metricsRead = true;
      if (offline === 1) evidence.offlineGauge = true;
      await page.locator("#gauges").evaluate((el, t) => { el.textContent = t; }, online + " online   ·   " + offline + " offline");
    };
    await readMetrics();
    timer = setInterval(() => readMetrics().catch(() => {}), 500);
    await caption("01    /    FLEETLINK     •     WEEK 7", "Three live rovers share the site. Watch the link for Rover-0001.");
    await pause(5400);
    await page.getByText("Acquire control").click();
    await expect(send).toBeEnabled();
    await caption("02    /    CLEAN LINK", "The operator holds a lease. Rover-0003 continues its patrol independently.");
    await pause(4700);
    await caption("03    /    NETWORK FADE", "The relay adds increasing delay to Rover-0001, up to 300 ms each way.");
    for (const ms of [40, 80, 125, 170, 215, 260, 300]) {
      link("ms=" + ms);
      await pause(950);
    }
    await caption("04    /    PREDICTION", "The model checks for a possible disconnect within ten seconds.");
    await pause(3800);
    evidence.blackout = at();
    link("blackout");
    await expect(rover).toContainText("LINK AT RISK", { timeout: 3800 });
    evidence.risk = at();
    await expect(send).toBeEnabled({ timeout: 400 });
    evidence.advisoryOnly = true;
    await caption("05    /    LINK AT RISK", "Risk alert. Commands still enabled.");
    await expect(rover).toContainText("OFFLINE", { timeout: 5500 });
    await expect(send).toBeDisabled();
    evidence.offline = at();
    await expect(page.getByTestId("Rover-0002")).toContainText("ONLINE");
    await caption("06    /    BLACKOUT", "The offline state disables commands. The other two rovers stay online.");
    await pause(5300);
    link("clean");
    evidence.restore = at();
    await caption("06    /    RESTORING THE LINK", "The relay is back. The simulator can reconnect.");
    await expect(rover).toContainText("ONLINE", { timeout: 10000 });
    await caption("07    /    REPLAY", "The link is online. Controls wait for fresh telemetry while buffered samples replay.");
    await expect(rover).not.toContainText("STALE", { timeout: 16500 });
    await expect(rover).not.toContainText("LINK AT RISK", { timeout: 8500 });
    evidence.freshOnline = at();
    await caption("08    /    FRESH DATA", "Rover-0001 has caught up. Check lease ownership before issuing a command.");
    await pause(3500);
    const model = require("../weekly/week-07/results/predictor.json");
    const result = model.models[model.selected];
    await caption("09    /    HELD-OUT SIMULATION RESULTS", `The selected model reached ${result.f1.toFixed(3)} F1 with a median ${result.median_first_lead_s} s lead before OFFLINE.`);
    await pause(5400);
    expect(evidence.offlineGauge).toBeTruthy();
    evidence.end = at();
    writeFileSync(dir + "/risk.json", JSON.stringify({ evidence, captions }, null, 2) + "\n");
  } finally {
    clearInterval(timer);
    link("clean");
    await ctx.close();
    await video.saveAs(dir + "/risk.webm");
    await video.delete();
    await browser.close();
  }
}
record().catch((err) => { console.error(err); process.exitCode = 1; });
