import fs from "node:fs";
import crypto from "node:crypto";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_ADMIN_PASSWORD || "QWaterE2E!Pass2026#";
const TOTP_SECRET = process.env.E2E_ADMIN_TOTP_SECRET || "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP";
const BACKEND_LOG_PATH = process.env.E2E_BACKEND_LOG_FILE || "";
const CLEAN_SOIL_PATH = process.env.E2E_CLEAN_SOIL_PATH || "/tmp/e2e_soil_clean.png";
const BLUR_SOIL_PATH = process.env.E2E_BLUR_SOIL_PATH || "/tmp/e2e_soil_blur.png";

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

async function loginAsDemoFarmerMobile(page: Page, mobile = "+919876543210") {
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

test.describe("Prompt 8 Farmer Mobile PWA, Soil OCR, Evidence, Reallocation & Notifications E2E", () => {
  test("360px mobile farmer flow: OTP, language/a11y, dashboard, blurry+clean soil OCR, request & offline draft sync + axe", async ({
    browser,
  }) => {
    const context = await browser.newContext({ viewport: { width: 360, height: 800 } });
    const page = await context.newPage();

    await loginAsDemoFarmerMobile(page, "+919876543210");

    // Verify 360px horizontal fit
    const scrollOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth
    );
    expect(scrollOverflow).toBeLessThanOrEqual(4);

    // Dismiss onboarding if first time
    const saveStartBtn = page.getByRole("button", { name: /save & continue|సేవ్ చేసి కొనసాగండి/i });
    if (await saveStartBtn.isVisible({ timeout: 2000 }).catch(() => false)) {
      await saveStartBtn.click();
      await expect(saveStartBtn).toBeHidden({ timeout: 6000 });
    }

    // Normalize to English first in case profile persisted a different locale from an earlier run
    const enStartBtn = page.getByRole("button", { name: /^(EN|English)$/i });
    if ((await enStartBtn.getAttribute("aria-pressed")) !== "true") {
      await enStartBtn.click();
      await expect(page.getByText(/Ask for more water/i)).toBeVisible({ timeout: 8000 });
    }

    // Core dashboard cards, prompt 10 disabled placeholder, demo & human-control notice
    await expect(page.getByText(/Voice Help \(Coming in Prompt 10\)|వాయిస్ సహాయం/i)).toBeDisabled();
    await expect(page.getByText(/My Village Water Source|మా గ్రామ నీటి వనరు/i)).toBeVisible();
    await expect(page.getByText(/Planned Village Water|ఈ వారం గ్రామానికి/i)).toBeVisible();
    await expect(page.getByText(/water tankers|నీటి ట్యాంకర్లు/i).first()).toBeVisible();
    await expect(page.getByText("WR-WALK-001")).toBeVisible();

    // Expand "How is this calculated?"
    await page.getByRole("button", { name: /How is this calculated|ఇది ఎలా లెక్కించబడిం|వివరాలను దాచండి/i }).click();
    await expect(page.getByText(/FAO-56 Penman-Monteith/i)).toBeVisible();

    // Toggle Large Text & High Contrast, switch briefly to Telugu & back to English
    await page.getByRole("button", { name: /Large Text|పెద్ద అక్షరాలు/i }).click();
    await page.getByRole("button", { name: /తెలుగు/i }).click();
    await expect(page.getByText(/అదనపు నీరు కోరండి/i)).toBeVisible({ timeout: 8000 });
    await page.getByRole("button", { name: /^(EN|English)$/i }).click();
    await expect(page.getByText(/Ask for more water/i)).toBeVisible({ timeout: 8000 });

    // Axe accessibility check at 360px on /farmer
    const axeDash = await new AxeBuilder({ page }).analyze();
    expect(axeDash.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    // Navigate to Guided Request 4-step workflow
    await page.getByRole("link", { name: /Ask for more water/i }).click();
    await expect(page).toHaveURL(/\/farmer\/request/);
    await expect(page.getByText(/Step 1 of 4/i)).toBeVisible();
    await page.getByRole("button", { name: /Next/i }).click();

    await expect(page.getByText(/Step 2 of 4/i)).toBeVisible();
    await page.locator("#crop-in").fill("Paddy BPT-5204");
    await page.locator("#acres-in").fill("6");
    await page.locator("#details-in").fill("E2E guided request: flowering crop tail minor deficit.");
    await page.getByRole("button", { name: /Next/i }).click();

    // Step 3: Upload blurry soil card -> quality gate gently asks for clearer photo
    await expect(page.getByText(/Step 3 of 4/i)).toBeVisible();
    const soilFileInput = page.locator('input[type="file"]').first();
    await soilFileInput.setInputFiles(BLUR_SOIL_PATH);
    await expect(page.getByText(/clearer photo|blurry/i).first()).toBeVisible({ timeout: 10_000 });

    // Upload crisp synthetic Soil Health Card PNG -> OCR extracts fields -> Farmer confirms
    await soilFileInput.setInputFiles(CLEAN_SOIL_PATH);
    await expect(page.getByText(/demo-validated OCR/i).first()).toBeVisible({ timeout: 10_000 });
    await page.getByRole("button", { name: /Confirm Card Values/i }).click();
    await expect(page.getByRole("button", { name: /^Confirmed$/i })).toBeVisible();

    const axeReq = await new AxeBuilder({ page }).analyze();
    expect(axeReq.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    await page.getByRole("button", { name: /Next/i }).click();
    await expect(page.getByText(/Step 4 of 4/i)).toBeVisible();
    await page.getByRole("button", { name: /Send Request/i }).click();
    await expect(page).toHaveURL(/\/farmer$/, { timeout: 10_000 });
    await expect(page.getByText(/Paddy BPT-5204/i).first()).toBeVisible();

    // Notifications & Privacy Axe + functional check
    await page.goto("/farmer/notifications");
    await expect(page.getByRole("heading", { name: /Messages & Alert Settings/i })).toBeVisible();
    const axeNotif = await new AxeBuilder({ page }).analyze();
    expect(axeNotif.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    await page.goto("/farmer/privacy");
    await expect(page.getByRole("button", { name: /Download My Data/i })).toBeVisible();
    const axePriv = await new AxeBuilder({ page }).analyze();
    expect(axePriv.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    // Offline draft queueing & automatic sync banner check
    await page.goto("/farmer/request");
    await page.getByRole("button", { name: /Next/i }).click();
    await page.locator("#details-in").fill("Offline draft queued during signal loss");
    await page.getByRole("button", { name: /Next/i }).click();
    await page.getByRole("button", { name: /Next/i }).click();
    await context.setOffline(true);
    await page.getByRole("button", { name: /Save Draft/i }).click();
    await expect(page.getByText(/Saved offline on your device/i)).toBeVisible();
    await context.setOffline(false);

    // Return to home and verify offline draft sync button actually syncs, then verify farmer RBAC cannot access admin portal
    await page.goto("/farmer");
    const syncBtn = page.getByRole("button", { name: /Sync .* saved draft/i });
    await expect(syncBtn).toBeVisible({ timeout: 8000 });
    await syncBtn.click();
    await expect(syncBtn).toBeHidden({ timeout: 8000 });
    await page.goto("/admin/requests");
    await expect(page).toHaveURL(/\/farmer/, { timeout: 8000 });

    await context.close();
  });

  test("admin reviews request w/ evidence checker + soil OCR boxes -> runs optimizer reallocation -> farmer sees outcome notice", async ({
    browser,
  }) => {
    const adminCtx = await browser.newContext({ viewport: { width: 1366, height: 860 } });
    const adminPage = await adminCtx.newPage();

    await loginAsOfficial(adminPage, "water_admin@qwater-ap.demo");

    // 1. Inspect Requests Queue w/ Evidence Checker + Fairness Audit & approve E2E request
    await adminPage.goto("/admin/requests");
    await expect(adminPage.getByRole("button", { name: /Queue Fairness Audit/i })).toBeVisible();
    await adminPage.getByRole("button", { name: /Queue Fairness Audit/i }).click();
    await expect(adminPage.getByText(/Assistive Queue Bias & Fairness Check/i)).toBeVisible();

    const rowTarget = adminPage.locator("tbody tr", { hasText: "Paddy BPT-5204" }).first();
    await expect(rowTarget).toBeVisible();
    await rowTarget.click();
    await expect(adminPage.getByText(/Assistive Evidence Check/i).first()).toBeVisible();
    await expect(adminPage.getByText(/Estimated Seasonal Demand/i).first()).toBeVisible();

    await adminPage.locator("#req-decision").selectOption("approved");
    await adminPage.locator("#req-app-vol").fill("0.04");
    await adminPage.locator("#req-notes").fill("Approved supplemental allocation after checking tail reach deficit.");
    await adminPage.getByRole("button", { name: /Record Decision/i }).click();
    await expect(adminPage.getByText(/Updated request/i).first()).toBeVisible({ timeout: 8000 });

    // 2. Inspect Soil Reports Queue w/ Image + OCR Bounding Boxes + Farmer Corrections & verify
    await adminPage.goto("/admin/soil-reports");
    await expect(adminPage.getByText(/Raw OCR vs Farmer Confirmed/i).first()).toBeVisible();
    await expect(adminPage.locator("img[alt*='Soil Health Card']").first()).toBeVisible();
    await adminPage.locator("#soil-notes").fill("Verified OCR extracted values against scanned card.");
    await adminPage.getByRole("button", { name: /Record Soil Verification/i }).click();
    await expect(adminPage.getByText(/Verified soil report/i).first()).toBeVisible({ timeout: 8000 });

    // 3. Reallocation Optimizer Run & Approval
    await adminPage.goto("/admin/optimizer");
    await adminPage.getByLabel(/Run Title/i).fill("Krishna Post-Request Reallocation E2E");
    await adminPage.getByRole("button", { name: /Run Optimization/i }).click();
    await expect(
      adminPage
        .locator("div.rounded-md.border", { hasText: "Krishna Post-Request Reallocation E2E" })
        .filter({ hasText: "completed_pending_approval" })
        .first()
    ).toBeVisible({ timeout: 25_000 });

    await adminPage.goto("/admin/allocations");
    const runRow = adminPage.locator("tbody tr", { hasText: "Krishna Post-Request Reallocation E2E" }).first();
    await expect(runRow).toBeVisible({ timeout: 10_000 });
    await runRow.click();
    const commentBox = adminPage.locator("form textarea").first();
    if (await commentBox.isVisible({ timeout: 3000 }).catch(() => false)) {
      await commentBox.fill("Approving reallocation including approved farmer additional water requests.");
      await adminPage.getByRole("button", { name: /Approve Recommendation/i }).click();
      await expect(
        adminPage
          .locator("tbody tr", { hasText: "Krishna Post-Request Reallocation E2E" })
          .getByText(/approved|awaiting_second_approval/i)
          .first()
      ).toBeVisible({ timeout: 10_000 });
    }
    await adminCtx.close();

    // 4. Verify Farmer sees updated outcome & notification cleanly on mobile viewport
    const farmerCtx = await browser.newContext({ viewport: { width: 360, height: 800 } });
    const farmerPage = await farmerCtx.newPage();
    await loginAsDemoFarmerMobile(farmerPage, "+919876543210");
    await farmerPage.goto("/farmer/notifications");
    await expect(farmerPage.getByText(/Request approved|Water plan includes/i).first()).toBeVisible({ timeout: 10_000 });
    await farmerCtx.close();
  });
});
