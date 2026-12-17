#!/usr/bin/env node
/**
 * Measure live Core Web Vitals (FCP, LCP, CLS, TTFB, Load) and transferred JS bundle KB
 * across Q-WATER AP routes using headless Chromium + CDP.
 * Requires frontend build (`npm run build`) and spawns `npx next start -p 3006`.
 */
import { spawn } from "node:child_process";
import path from "node:path";
import process from "node:process";
import { chromium } from "/Users/nithishkumarreddy/Documents/qaic/frontend/node_modules/playwright/index.mjs";

const FRONTEND_DIR = path.resolve(process.cwd(), "frontend");
const PORT = 3005;
const BASE = `http://localhost:${PORT}`;
const API_BASE = "http://localhost:8000";

async function waitForServer(url, timeoutMs = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const r = await fetch(url);
      if (r.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function measureRoute(context, routePath, label) {
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send("Network.enable");

  let jsEncodedBytes = 0;
  let jsDecodedBytes = 0;
  let totalEncodedBytes = 0;
  let jsCount = 0;
  const reqUrls = new Map();

  cdp.on("Network.responseReceived", (ev) => {
    reqUrls.set(ev.requestId, {
      url: ev.response.url,
      mime: ev.response.mimeType,
      type: ev.type,
    });
  });
  cdp.on("Network.loadingFinished", (ev) => {
    totalEncodedBytes += ev.encodedDataLength || 0;
    const info = reqUrls.get(ev.requestId);
    if (info && (info.type === "Script" || info.url.endsWith(".js") || info.mime.includes("javascript"))) {
      jsEncodedBytes += ev.encodedDataLength || 0;
      jsCount += 1;
    }
  });

  await page.addInitScript(() => {
    window.__qwaterPerf = { fcp: null, lcp: null, cls: 0 };
    try {
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (entry.name === "first-contentful-paint") {
            window.__qwaterPerf.fcp = Math.round(entry.startTime);
          }
        }
      }).observe({ type: "paint", buffered: true });
      new PerformanceObserver((list) => {
        const entries = list.getEntries();
        if (entries.length) {
          window.__qwaterPerf.lcp = Math.round(entries[entries.length - 1].startTime);
        }
      }).observe({ type: "largest-contentful-paint", buffered: true });
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) {
            window.__qwaterPerf.cls += entry.value;
          }
        }
      }).observe({ type: "layout-shift", buffered: true });
    } catch {
      // ignore
    }
  });

  const consoleErrors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  await page.goto(`${BASE}${routePath}`, { waitUntil: "domcontentloaded", timeout: 15000 });
  await page.waitForTimeout(1600);

  const metrics = await page.evaluate(() => {
    const nav = performance.getEntriesByType("navigation")[0];
    const scripts = performance
      .getEntriesByType("resource")
      .filter((r) => r.initiatorType === "script" || r.name.endsWith(".js"));
    const decodedJs = scripts.reduce((acc, s) => acc + (s.decodedBodySize || 0), 0);
    return {
      ttfbMs: nav ? Math.round(nav.responseStart - nav.requestStart) : null,
      domContentLoadedMs: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
      loadMs: nav ? Math.round(nav.loadEventEnd) : null,
      fcpMs: window.__qwaterPerf?.fcp ?? null,
      lcpMs: window.__qwaterPerf?.lcp ?? null,
      cls: Number((window.__qwaterPerf?.cls ?? 0).toFixed(4)),
      decodedJsKb: Number((decodedJs / 1024).toFixed(1)),
    };
  });

  await cdp.detach().catch(() => undefined);
  await Promise.race([page.close(), new Promise((r) => setTimeout(r, 2000))]);
  console.error("[perf] measured", routePath, "jsTransferredKb=", Number((jsEncodedBytes / 1024).toFixed(1)));

  return {
    route: routePath,
    label,
    jsRequests: jsCount,
    jsTransferredKb: Number((jsEncodedBytes / 1024).toFixed(1)),
    totalTransferredKb: Number((totalEncodedBytes / 1024).toFixed(1)),
    ...metrics,
    consoleErrorCount: consoleErrors.length,
    consoleErrors: consoleErrors.slice(0, 5),
  };
}

async function main() {
  console.error("[perf] starting next start on", PORT);
  const srv = spawn(
    path.join(FRONTEND_DIR, "node_modules/.bin/next"),
    ["start", "-p", String(PORT), "-H", "localhost"],
    { cwd: FRONTEND_DIR, stdio: ["ignore", "ignore", "pipe"], env: { ...process.env, NODE_ENV: "production" } }
  );
  srv.stderr?.on("data", (d) => console.error("[next stderr]", d.toString().trim()));

  try {
    await waitForServer(`${BASE}/api/health`);
    console.error("[perf] next server ready; launching chrome");
    const browser = await chromium.launch({ headless: true, channel: "chrome" });
    console.error("[perf] chrome launched");

    // Public unauthenticated metrics
    const publicCtx = await browser.newContext({ viewport: { width: 1366, height: 860 } });
    const results = [];
    for (const [p, lbl] of [
      ["/", "Public Landing"],
      ["/login", "Login Page"],
      ["/offline", "Offline PWA Page"],
      ["/map", "Public GIS Map"],
    ]) {
      console.error("[perf] measuring", p);
      results.push(await measureRoute(publicCtx, p, lbl));
    }
    console.error("[perf] closing publicCtx");
    await Promise.race([publicCtx.close(), new Promise((r) => setTimeout(r, 2000))]);

    // Check if local backend :8000 is running so we can measure authenticated /farmer (360px mobile) & /admin
    let backendUp = false;
    try {
      const h = await fetch(`${API_BASE}/api/v1/health`, { signal: AbortSignal.timeout(2500) });
      backendUp = h.ok;
    } catch {
      backendUp = false;
    }
    console.error("[perf] backendUp =", backendUp);

    if (backendUp) {
      // Farmer 360px mobile measurement via seeded demo farmer OTP (9876543210)
      const fCtx = await browser.newContext({ viewport: { width: 360, height: 800 } });
      const fPage = await fCtx.newPage();
      await fPage.goto(`${BASE}/login?tab=farmer`, { waitUntil: "load" });
      await fPage.waitForSelector('#farmer-mobile', { timeout: 10000 });
      await fPage.fill('#farmer-mobile', "+919876543210");
      await fPage.click('button[type="submit"]');
      await fPage.waitForSelector('[data-testid="dev-otp-code"]', { timeout: 5000 }).catch(() => null);
      const devCode = await fPage.locator('[data-testid="dev-otp-code"]').textContent().catch(() => null);
      if (devCode && devCode.trim().length === 6) {
        await fPage.click('button:has-text("Use")').catch(async () => {
          const inp = fPage.locator('input[maxlength="6"], input[inputmode="numeric"]').first();
          await inp.fill(devCode.trim());
        });
        await fPage.click('button[type="submit"]');
        await fPage.waitForURL(/\/farmer/, { timeout: 10000 }).catch(() => null);
      }
      await fPage.close();
      if (devCode && devCode.trim().length === 6) {
        const state = await fCtx.storageState();
        const coldFarmerCtx = await browser.newContext({ viewport: { width: 360, height: 800 }, storageState: state });
        results.push(await measureRoute(coldFarmerCtx, "/farmer", "Farmer Portal (360px cold)"));
        await coldFarmerCtx.close();
      }
      await fCtx.close();

      // Admin overview measurement via demo quick login
      const aCtx = await browser.newContext({ viewport: { width: 1366, height: 860 } });
      const aPage = await aCtx.newPage();
      await aPage.goto(`${BASE}/login?tab=admin`, { waitUntil: "load" });
      await aPage.waitForSelector('[data-testid="demo-login-water_admin"]', { timeout: 8000 }).catch(() => null);
      const demoBtn = aPage.locator('[data-testid="demo-login-water_admin"]').first();
      if (await demoBtn.count()) {
        await demoBtn.click();
        await aPage.waitForURL(/\/admin/, { timeout: 10000 }).catch(() => null);
        await aPage.close();
        const aState = await aCtx.storageState();
        const coldAdminCtx = await browser.newContext({ viewport: { width: 1366, height: 860 }, storageState: aState });
        results.push(await measureRoute(coldAdminCtx, "/admin", "Admin Overview (1366px cold)"));
        await coldAdminCtx.close();
      } else {
        await aPage.close();
      }
      await aCtx.close();
    }

    await browser.close();
    console.log(JSON.stringify({ backendUp, results }, null, 2));
  } finally {
    srv.kill("SIGKILL");
  }
}

main()
  .then(() => process.exit(0))
  .catch((err) => {
    console.error(err);
    process.exit(1);
  });
