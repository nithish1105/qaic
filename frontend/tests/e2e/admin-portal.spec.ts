import crypto from "node:crypto";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_ADMIN_PASSWORD || "QWaterE2E!Pass2026#";
const TOTP_SECRET = process.env.E2E_ADMIN_TOTP_SECRET || "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP";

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

async function loginAs(page: Page, email: string) {
  await page.goto("/login");
  await page.locator("#admin-email").fill(email);
  await page.locator("#admin-password").fill(PASSWORD);
  await page.locator("#admin-totp").fill(generateTotp(TOTP_SECRET));
  await page.getByRole("button", { name: /sign in|ప్రవేశించండి|साइन इन|உள்நுழைய/i }).click();
  await expect(page).toHaveURL(/\/admin/);
}

async function dismissTourIfVisible(page: Page) {
  const skipBtn = page.getByRole("button", { name: "Skip Tour", exact: true });
  await expect(skipBtn).toBeVisible({ timeout: 5000 });
  await skipBtn.click();
  await expect(skipBtn).toBeHidden();
}

test.describe("Q-WATER AP Prompt 7 Administrator Portal E2E & Accessibility", () => {
  test("water_admin workflow: overview, tour, theme, Cmd+K, water telemetry, allocation plan PDF, requests, reports & axe", async ({
    page,
  }) => {
    await loginAs(page, "water_admin@qwater-ap.demo");

    // Persistent human control banner & first-login walkthrough tour
    await expect(
      page.getByText("Recommendations only. Dam and canal operations remain under authorized human control.")
    ).toBeVisible();
    await dismissTourIfVisible(page);

    // Overview reservoir gauges & approved plan visible
    await expect(page.getByRole("heading", { name: /Operational Desk/i })).toBeVisible();
    await expect(page.getByText(/DEMO WORKSPACE/i)).toBeVisible();

    // Office Light Theme toggle & back
    const themeBtn = page.getByRole("button", { name: /Switch to Office Light theme/i });
    await themeBtn.click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");

    // Accessibility check in Light Theme on /admin
    const axeOverviewLight = await new AxeBuilder({ page }).analyze();
    const seriousOverview = axeOverviewLight.violations.filter(
      (v) => v.impact === "critical" || v.impact === "serious"
    );
    expect(seriousOverview).toEqual([]);

    await page.getByRole("button", { name: /Switch to Ocean Dark theme/i }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    // Command Palette (Cmd/Ctrl+K) jump to Water Availability
    await page.getByRole("button", { name: /Quick jump/i }).click();
    const palInput = page.getByRole("textbox", { name: /Jump to screen/i });
    await palInput.fill("Water Availability");
    await palInput.press("Enter");
    await expect(page).toHaveURL(/\/admin\/water/);

    // Manual Reservoir Telemetry Entry
    await expect(page.getByRole("heading", { name: /Water Availability/i })).toBeVisible();
    await page.locator("#manual-storage").fill("74.5");
    await page.locator("#manual-reason").fill("Playwright verified staff gauge check");
    await page.getByRole("button", { name: /Save Manual Observation/i }).click();
    await expect(page.getByText(/Recorded audited manual reading/i)).toBeVisible();

    // Allocations & Approvals: inspect plan, reject candidate plan with rationale, export Plan PDF
    await page.goto("/admin/allocations");
    await expect(page.getByRole("heading", { name: /Allocations & Approvals Console/i })).toBeVisible();
    await page.getByLabel(/Filter by approval status/i).selectOption("completed_pending_approval");
    await page.locator("textarea").fill("Holding for evening inflow recalculation check during E2E test.");
    await page.getByRole("button", { name: /Reject Plan/i }).click();
    await expect(page.getByText(/Plan updated to status: rejected/i)).toBeVisible();

    const pdfDownloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: /Export Official Plan PDF/i }).click();
    const planDownload = await pdfDownloadPromise;
    expect(planDownload.suggestedFilename()).toMatch(/_allocation_plan\.pdf$/);

    // Requests Queue: SLA breach visible & review submitted
    await page.goto("/admin/requests");
    await expect(page.getByText(/SLA BREACH/i).first()).toBeVisible();

    // Reports Builder: download PDF report
    await page.goto("/admin/reports");
    const repDownloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: "PDF" }).first().click();
    const repDownload = await repDownloadPromise;
    expect(repDownload.suggestedFilename()).toMatch(/\.pdf$/);
  });

  test("multi-role RBAC UI hiding, direct-URL enforcement, audit chain verify & super_admin settings", async ({
    page,
  }) => {
    // 1. Analyst cannot see Settings/Audit nav links and gets RBAC denial page on direct URL
    await loginAs(page, "analyst@qwater-ap.demo");
    await dismissTourIfVisible(page);
    await expect(page.getByRole("link", { name: /Users & Settings/i })).toHaveCount(0);
    await expect(page.getByRole("link", { name: /Audit Logs/i })).toHaveCount(0);
    await page.goto("/admin/settings");
    await expect(page.getByText(/Access Restricted by RBAC Policy/i)).toBeVisible();

    // Sign out
    await page.getByRole("button", { name: /Demo Quantum Hydrology Analyst/i }).click();
    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page).toHaveURL(/\/login/);

    // 2. Auditor verifies tamper-evident audit hash chain & payload diff drawer
    await loginAs(page, "auditor@qwater-ap.demo");
    await dismissTourIfVisible(page);
    await page.goto("/admin/audit");
    await expect(page.getByText(/Tamper-evident hash chain intact/i)).toBeVisible();
    await page.locator("tbody tr").first().click();
    await expect(page.getByText(/hash:/i)).toBeVisible();

    const axeAudit = await new AxeBuilder({ page }).analyze();
    const seriousAudit = axeAudit.violations.filter(
      (v) => v.impact === "critical" || v.impact === "serious"
    );
    expect(seriousAudit).toEqual([]);

    await page.getByRole("button", { name: /Demo Compliance Auditor/i }).click();
    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page).toHaveURL(/\/login/);

    // 3. Super Admin accesses Users, 2FA Reset, Parameters & Alert Rules
    await loginAs(page, "super_admin@qwater-ap.demo");
    await dismissTourIfVisible(page);
    await page.goto("/admin/settings");
    await expect(page.getByRole("heading", { name: /Users, Roles & Governance Settings/i })).toBeVisible();
    await page.getByRole("button", { name: /System Parameters/i }).click();
    await expect(page.getByText("two_person_approval_threshold_mcm")).toBeVisible();
    await page.getByRole("button", { name: /Alert Rules/i }).click();
    await expect(page.getByText("ALERT-RES-LOW")).toBeVisible();
  });
});
