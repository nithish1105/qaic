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

test.describe("Q-WATER AP Prompt 9 Godavari-Krishna Transfer Scenario Module", () => {
  test("water_admin workflow: baseline comparison, infeasibility repair, D3 charts, legal compliance, PDF brief, mark recommended & axe", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    page.on("pageerror", (err) => consoleErrors.push(err.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await loginAs(page, "water_admin@qwater-ap.demo");
    await dismissTourIfVisible(page);

    await page.goto("/admin/transfers");
    await expect(
      page.getByRole("heading", { name: /Godavari–Krishna Inter-Basin Transfer Scenarios/i })
    ).toBeVisible();

    // Persistent governance notice & provenance always visible
    await expect(
      page.getByText(/Scenario analysis only\. Water transfer decisions and operations remain with authorized authorities\./i)
    ).toBeVisible();
    await expect(page.getByText(/Demo data/i).first()).toBeVisible();

    // Symmetric split-screen basins
    await expect(page.getByText(/Godavari Basin \(Source \/ Donor\)/i)).toBeVisible();
    await expect(page.getByText(/Krishna Basin \(Receiving\)/i)).toBeVisible();

    // Switch spatial view to Logical Schematic and back to Dual-Basin Flow
    await page.getByRole("tab", { name: /Logical Schematic/i }).click();
    await expect(page.locator(".react-flow")).toBeVisible();
    await page.getByRole("tab", { name: /Dual-Basin Flow/i }).click();

    // First-class No Transfer baseline present alongside paired Gain/Cost metrics
    await expect(page.getByText(/First-Class Baseline/i)).toBeVisible();
    await expect(page.getByRole("heading", { name: /Paired Value of Transfer/i })).toBeVisible();

    // Inspect stressed User-Defined scenario -> shows Infeasible + What Would Need to Change
    await page.getByRole("button", { name: /User-Defined Transfer Profile/i }).click();
    await expect(page.getByText(/What Would Need to Change/i)).toBeVisible();

    // Return to Conservative (feasible) -> mark Recommended for Discussion with rationale & download Brief PDF
    await page.getByRole("button", { name: /Conservative Transfer/i }).click();
    const briefDownloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: /Download Decision Brief \(PDF\)/i }).click();
    const briefDownload = await briefDownloadPromise;
    expect(briefDownload.suggestedFilename()).toMatch(/decision-brief\.pdf$/i);

    await page.getByRole("button", { name: /Mark Recommended for Discussion/i }).click();
    await page
      .locator("#tr-rationale-input")
      .fill("Conservative diversion protects >=25% Godavari donor reserve while easing Krishna tail shortage.");
    await page.getByRole("button", { name: /Confirm & Audit/i }).click();
    await expect(page.getByText(/marked 'Recommended for Discussion'/i)).toBeVisible();

    // Switch to Trajectories & Sensitivity D3 Charts tab
    await page.getByRole("tab", { name: /Trajectories & Sensitivity/i }).click();
    await expect(page.getByRole("heading", { name: /Weekly Transfer Schedule/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /Synchronized Basin Storage Trajectories/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /Basin Trade-Off Pareto Frontier/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /Sensitivity & Tipping Points/i })).toBeVisible();
    await expect(page.getByText(/Source-Basin/i).first()).toBeVisible({ timeout: 15000 });

    // Switch to Legal & Matrix tab
    await page.getByRole("tab", { name: /Legal & Matrix/i }).click();
    await expect(page.getByText(/GWDT \//i).first()).toBeVisible();
    await expect(page.getByRole("heading", { name: /3×3 Dual-Basin Inflow Matrix/i })).toBeVisible();

    // Create & solve a brand-new scenario set without legal constraints -> verify constraint_not_defined block
    await page.getByRole("button", { name: /New Scenario Set/i }).click();
    await page.locator("#tb-title").fill("E2E Unconstrained Check Set");
    await page.locator("#tb-horizon").fill("4");
    // Uncheck all constraint checkboxes to verify constraint_not_defined blocking in UI
    const checkboxes = page.locator("input[type='checkbox']");
    const chkCount = await checkboxes.count();
    for (let i = 0; i < chkCount; i++) {
      const box = checkboxes.nth(i);
      const lblText = (await box.locator("..").innerText()).toLowerCase();
      if (
        lblText.includes("tribunal") ||
        lblText.includes("diversion") ||
        lblText.includes("award") ||
        lblText.includes("environmental") ||
        lblText.includes("drinking")
      ) {
        if (await box.isChecked()) {
          await box.uncheck();
        }
      }
    }
    await page.getByRole("button", { name: /Create & Solve All 5 Scenarios/i }).click();
    await expect(page.getByText(/Constraint Warning:/i)).toBeVisible({ timeout: 25000 });
    await expect(page.getByText(/Blocked from Feasible Status/i).first()).toBeVisible({ timeout: 25000 });

    // Accessibility check on loaded transfer workspace
    const axe = await new AxeBuilder({ page }).analyze();
    const serious = axe.violations.filter(
      (v) => v.impact === "critical" || v.impact === "serious"
    );
    expect(serious).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test("RBAC enforcement across analyst (no govern/brief) and auditor (read-only)", async ({
    page,
  }) => {
    await loginAs(page, "analyst@qwater-ap.demo");
    await dismissTourIfVisible(page);
    await page.goto("/admin/transfers");
    await expect(page.getByRole("button", { name: /New Scenario Set/i })).toBeVisible();
    await expect(page.getByText(/Analyst mode:/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /Download Decision Brief \(PDF\)/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Mark Recommended for Discussion/i })).toHaveCount(0);

    await page.getByRole("button", { name: /Demo Quantum Hydrology Analyst/i }).click();
    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page).toHaveURL(/\/login/);

    await loginAs(page, "auditor@qwater-ap.demo");
    await dismissTourIfVisible(page);
    await page.goto("/admin/transfers");
    await expect(page.getByText(/Read-only audit view/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /New Scenario Set/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Mark Recommended for Discussion/i })).toHaveCount(0);
  });
});
