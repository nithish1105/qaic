import fs from "node:fs";
import crypto from "node:crypto";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_ADMIN_PASSWORD || "QWaterE2E!Pass2026#";
const TOTP_SECRET = process.env.E2E_ADMIN_TOTP_SECRET || "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP";
const BACKEND_LOG_PATH = process.env.E2E_BACKEND_LOG_FILE || "";

function generateTotp(secretBase32: string): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const cleaned = secretBase32.replace(/=+$/, "").toUpperCase();
  let bits = "";
  for (const ch of cleaned) {
    const val = alphabet.indexOf(ch);
    if (val >= 0) bits += val.toString(2).padStart(5, "0");
  }
  const bytes: number[] = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) {
    bytes.push(Number.parseInt(bits.slice(i, i + 8), 2));
  }
  const counter = Math.floor(Date.now() / 1000 / 30);
  const msg = Buffer.alloc(8);
  msg.writeBigUInt64BE(BigInt(counter), 0);
  const hmac = crypto.createHmac("sha1", Buffer.from(bytes)).update(msg).digest();
  const offset = hmac[hmac.length - 1] & 0x0f;
  const code =
    (((hmac[offset] & 0x7f) << 24) |
      ((hmac[offset + 1] & 0xff) << 16) |
      ((hmac[offset + 2] & 0xff) << 8) |
      (hmac[offset + 3] & 0xff)) %
    1_000_000;
  return String(code).padStart(6, "0");
}

function tryReadLatestOtpFromBackendLog(prevLength: number): string | null {
  if (!BACKEND_LOG_PATH || !fs.existsSync(BACKEND_LOG_PATH)) {
    return null;
  }
  const raw = fs.readFileSync(BACKEND_LOG_PATH, "utf8").slice(prevLength);
  const matches = [...raw.matchAll(/OTP=(\d{6})\b/g)];
  return matches.length > 0 ? matches[matches.length - 1][1] : null;
}

async function loginAsOfficial(page: Page, email: string) {
  await page.goto("/login");
  await page.locator("#admin-email").fill(email);
  await page.locator("#admin-password").fill(PASSWORD);
  await page.locator("#admin-totp").fill(generateTotp(TOTP_SECRET));
  await page.getByRole("button", { name: /sign in|ప్రవేశించండి|साइन इन|உள்நுழைய/i }).click();
  await expect(page).toHaveURL(/\/admin/);
  const skipBtn = page.getByRole("button", { name: "Skip Tour", exact: true });
  await expect(skipBtn).toBeVisible({ timeout: 8000 });
  await skipBtn.click();
  await expect(skipBtn).toBeHidden({ timeout: 5000 });
}

async function loginAsDemoFarmer(page: Page, mobile = "+919876543210") {
  const prevLen = BACKEND_LOG_PATH && fs.existsSync(BACKEND_LOG_PATH) ? fs.statSync(BACKEND_LOG_PATH).size : 0;
  await page.goto("/login");
  await page.getByRole("button", { name: /farmer|రైతు|किसान|விவசாயி/i }).click();
  await page.locator("#farmer-mobile").fill(mobile);
  await page.getByRole("button", { name: /send otp|otp పంపండి|otp भेजें/i }).click();
  await expect(page.locator("#farmer-otp")).toBeVisible({ timeout: 10_000 });

  let otpValue: string | null = null;
  await expect
    .poll(
      () => {
        otpValue = tryReadLatestOtpFromBackendLog(prevLen);
        return otpValue;
      },
      { timeout: 8000 }
    )
    .not.toBeNull();
  await page.locator("#farmer-otp").fill(otpValue!);
  await page.getByRole("button", { name: /verify|ధృవీకరించండి|सत्यापित/i }).click();
  await expect(page).toHaveURL(/\/farmer/, { timeout: 12_000 });
}

test.describe("Prompt 10 IoT Telemetry, Groundwater Analytics & Multilingual Assistant E2E", () => {
  test("admin groundwater & IoT workspace: sensor fleet map, detail drawer, D3 charts, kriging, recharge, QC review, command assistant & axe", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    page.on("pageerror", (err) => consoleErrors.push(err.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await loginAsOfficial(page, "water_admin@qwater-ap.demo");
    await page.goto("/admin/groundwater");

    await expect(
      page.getByRole("heading", { name: /Groundwater Analytics & IoT Sensor Network/i })
    ).toBeVisible();
    await expect(page.getByText(/Demo data · Validated QC Only/i)).toBeVisible();
    await expect(page.getByText(/Telemetry Nodes \(/i)).toBeVisible();

    // Open device detail drawer from fleet node button
    await page.getByRole("button", { name: /SIM-PZ-KRS-01/i }).first().click();
    const drawer = page.getByRole("dialog", { name: /IoT Device Details Drawer/i });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText(/Raw → Corrected/i)).toBeVisible();
    await drawer.getByRole("button", { name: /Close device drawer/i }).click();
    await expect(drawer).toBeHidden();

    // Switch to Groundwater & Recharge Analytics tab -> D3 charts + Kriging + Rough Estimate + Feedback Loop
    await page.getByRole("button", { name: /Groundwater & Recharge/i }).click();
    await expect(page.getByRole("img", { name: /D3 Hydrogeological time-series chart/i })).toBeVisible();
    await expect(page.getByText(/indicative rough estimate only/i)).toBeVisible();
    await expect(page.getByRole("heading", { name: /Level-Change Surface & Cross-Validation/i })).toBeVisible();
    await page.getByRole("button", { name: /^IDW$/i }).click();
    await page.getByRole("button", { name: /Ordinary Kriging/i }).click();
    await expect(page.getByRole("heading", { name: /Command Area Feedback Loop/i })).toBeVisible();

    // Switch to QC Queue & Alerts tab -> Evaluate IoT alert rules cleanly
    await page.getByRole("button", { name: /QC Queue, Alerts & Export/i }).click();
    await page.getByRole("button", { name: /Evaluate IoT Alert Rules/i }).click();
    await expect(page.getByText(/Evaluated \d+ rule\(s\)|Triggered \d+ alert\(s\)/i)).toBeVisible();

    // Open Command Palette Official Read-Only Assistant tab & run grounded query
    await page.keyboard.press("Meta+k").catch(() => {});
    const searchBtn = page.getByRole("button", { name: /Search \(⌘K\)/i });
    if (await searchBtn.isVisible().catch(() => false)) {
      await searchBtn.click();
    }
    const officialTab = page.getByRole("button", { name: /Read-Only Official Assistant/i });
    await expect(officialTab).toBeVisible({ timeout: 5000 });
    await officialTab.click();
    await page.getByRole("button", { name: /Summarize district groundwater status/i }).click();
    await expect(page.getByTestId("admin-assistant-panel").getByText(/Grounded/i)).toBeVisible({ timeout: 8000 });
    await page.keyboard.press("Escape");

    // Accessibility check (allow WebGL MapLibre canvas internal aria edge cases; assert zero critical/serious violations)
    await page.getByRole("button", { name: /Groundwater & Recharge/i }).click();
    const axe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa"])
      .disableRules(["color-contrast"])
      .analyze();
    const severe = axe.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
    expect(severe).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test("farmer 360px mobile flow: plain groundwater & soil cards, floating multilingual voice assistant, Telugu grounded reply & guided prefill (no auto-submit)", async ({
    browser,
  }) => {
    const context = await browser.newContext({ viewport: { width: 360, height: 800 } });
    const page = await context.newPage();

    await loginAsDemoFarmer(page, "+919876543210");
    const saveStartBtn = page.getByRole("button", { name: /save & continue|సేవ్ చేసి కొనసాగండి/i });
    if (await saveStartBtn.isVisible({ timeout: 2000 }).catch(() => false)) {
      await saveStartBtn.click();
    }

    // Verify 360px horizontal layout fit
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(4);

    // Groundwater & Soil Moisture cards visible with plain language (ZERO MCM technical recharge units)
    const cards = page.getByTestId("farmer-gw-soil-cards");
    await expect(cards).toBeVisible();
    const cardsText = await cards.innerText();
    expect(cardsText).not.toMatch(/specific yield|MCM|recharge/i);

    // Open Floating Assistant & ask in Telugu
    await page.getByTestId("farmer-assistant-fab").click();
    const drawer = page.getByTestId("farmer-assistant-drawer");
    await expect(drawer).toBeVisible();

    const input = drawer.getByPlaceholder(/Ask about village water/i);
    await input.fill("మా గ్రామంలో భూగర్భ జలాలు ఎలా ఉన్నాయి?");
    await drawer.getByRole("button", { name: /^Send$/i }).click();
    await expect(drawer.getByText(/Grounded/i)).toBeVisible({ timeout: 8000 });

    // Guided water request prefill links to /farmer/request WITHOUT auto-submitting
    await input.fill("I want to prepare a new additional water request");
    await drawer.getByRole("button", { name: /^Send$/i }).click();
    const prefillLink = drawer.getByRole("link", { name: /Open Pre-Filled Request Form/i });
    await expect(prefillLink).toBeVisible({ timeout: 8000 });
    await prefillLink.click();
    await expect(page).toHaveURL(/\/farmer\/request\?prefill=1/);

    await context.close();
  });
});
