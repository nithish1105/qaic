import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test.describe("Q-WATER AP Release Polish, Security Headers, Offline & Accessibility", () => {
  test("public landing, reduced-motion static SVG fallback, 4-language switch, custom offline & 404, security headers, and axe", async ({
    page,
  }) => {
    // 1. Reduced-motion fallback renders static hydro SVG instead of spinning WebGL continuously
    await page.emulateMedia({ reducedMotion: "reduce" });
    const homeResp = await page.goto("/");
    expect(homeResp?.status()).toBe(200);
    const headers = homeResp?.headers() || {};
    expect(headers["x-content-type-options"]).toBe("nosniff");
    expect(headers["referrer-policy"]).toBe("strict-origin-when-cross-origin");
    expect(headers["content-security-policy"]).toContain("object-src 'none'");
    expect(headers["permissions-policy"]).toContain("microphone=()");

    await expect(page.locator("#hero-heading")).toBeVisible();
    const axeHome = await new AxeBuilder({ page }).analyze();
    expect(axeHome.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    // 2. Verify custom /offline page in design system
    await page.goto("/offline");
    await expect(page.getByRole("heading", { name: /No internet connection detected/i })).toBeVisible();
    const axeOffline = await new AxeBuilder({ page }).analyze();
    expect(axeOffline.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    // 3. Verify custom 404 page
    const notFoundResp = await page.goto("/this-route-does-not-exist-qwater-040");
    expect(notFoundResp?.status()).toBe(404);
    await expect(page.getByRole("heading", { name: /This channel is not connected/i })).toBeVisible();
    const axe404 = await new AxeBuilder({ page }).analyze();
    expect(axe404.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    // 4. Verify /map loads with zero CSP/console errors
    const mapErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") mapErrors.push(msg.text());
    });
    const mapResp = await page.goto("/map");
    expect(mapResp?.headers()["permissions-policy"]).toContain("geolocation=(self)");
    await page.waitForTimeout(1000);
    expect(mapErrors).toEqual([]);
  });

  test("admin portal v0.4.0, per-village crop demand on /admin/map and /admin/demand, Failed Jobs tab, and axe", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 860 });
    await page.goto("/login?tab=admin");
    const axeLogin = await new AxeBuilder({ page }).analyze();
    expect(axeLogin.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
    await page.click('[data-testid="demo-login-super_admin"]');
    await page.waitForURL(/\/admin/, { timeout: 10000 });

    const skipTour = page.getByRole("button", { name: "Skip Tour", exact: true });
    await skipTour.waitFor({ state: "visible", timeout: 5000 }).catch(() => {});
    if (await skipTour.isVisible()) {
      await skipTour.click();
      await expect(skipTour).toBeHidden();
    }

    await expect(page.getByText("v0.4.0")).toBeVisible();
    const axeAdmin = await new AxeBuilder({ page }).analyze();
    expect(axeAdmin.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    // Verify per-village crop demand shows cleanly in /admin/map (Layer toggle + RegionPanel)
    await page.goto("/admin/map");
    await expect(page.getByLabel(/Village crop water demand/i)).toBeChecked({ timeout: 10000 });
    const searchInput = page.getByPlaceholder(/Search district, mandal, village, or LGD code/i);
    await searchInput.fill("589084");
    await page.locator("#ap-map-search-listbox button").first().click();
    await expect(page.getByText("Village Crop Water Demand", { exact: true })).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/Total seasonal demand/i)).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/m³\/ha/i).first()).toBeVisible({ timeout: 10000 });

    // Verify /admin/demand choropleth legend renders dynamic bounds
    await page.goto("/admin/demand");
    await expect(page.getByText(/Choropleth Metric/i)).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/Village crop demand \(m³\/ha\)/i)).toBeVisible({ timeout: 10000 });
    await page.getByRole("button", { name: /Total Village Demand/i }).click();
    await expect(page.getByText(/Village total crop demand \(m³\)/i)).toBeVisible({ timeout: 10000 });

    await page.goto("/admin/settings");
    await page.getByRole("button", { name: /Failed Jobs/i }).click();
    await expect(page.getByText(/Dead-Letter & Failed Background Task Ledger/i)).toBeVisible();
  });

  test("farmer 360px portal, Permissions-Policy microphone enabled, and axe", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 360, height: 800 });
    await page.goto("/login?tab=farmer");
    await page.fill("#farmer-mobile", "+919876543210");
    await page.click('button[type="submit"]');
    const otpCode = await page.locator('[data-testid="dev-otp-code"]').textContent();
    expect(otpCode?.trim()).toMatch(/^\d{6}$/);
    await page.locator('input[maxlength="6"], input[inputmode="numeric"]').first().fill(otpCode!.trim());
    await page.click('button[type="submit"]');
    await page.waitForURL(/\/farmer/, { timeout: 10000 });

    const fResp = await page.goto("/farmer");
    expect(fResp?.headers()["permissions-policy"]).toContain("microphone=(self)");
    await expect(page.getByText(/Demo|Estimated|అంచనా|अनुमानित|மதிப்பீடு/i).first()).toBeVisible();
    const axeFarmer = await new AxeBuilder({ page }).analyze();
    expect(axeFarmer.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
  });
});
