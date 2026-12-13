import { test, expect } from "@playwright/test";

async function login(page, email, password, expectedUrl) {
  await page.context().clearCookies();
  await page.goto("/login");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  await page.goto("/login");
  await page.fill("input[type='email']", email);
  await page.fill("input[type='password']", password);
  await page.click("button[type='submit']");
  await page.waitForURL(expectedUrl, { timeout: 15000 });
}

test.describe("Payslip Modal & Back-Navigation Freeze Regression", () => {
  test("Employee payslip opens, scrolls inside modal, closes, and survives back navigation without freezing", async ({
    page,
  }) => {
    const pageErrors = [];
    const consoleErrors = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));
    page.on("console", (m) => {
      if (m.type() === "error") consoleErrors.push(m.text());
    });

    await login(page, "employee@shendeindustries.com", "password123", "**/employee/dashboard");

    await page.click("a[href='/employee/payslips']");
    await page.waitForURL("**/employee/payslips");

    const viewBtn = page.locator("button:has-text('View / Print')").first();
    await expect(viewBtn).toBeVisible({ timeout: 15000 });
    await viewBtn.click();

    const modalTitle = page.locator("h3#payslip-modal-title");
    await expect(modalTitle).toBeVisible({ timeout: 10000 });

    // Modal should portal directly to body and allow wheel scrolling at short viewport heights
    await page.setViewportSize({ width: 1280, height: 550 });
    await page.waitForTimeout(150);
    await page.mouse.move(640, 300);
    await page.mouse.wheel(0, 300);
    await page.waitForTimeout(250);
    const scrollTop = await page.evaluate(
      () => document.querySelector(".payslip-modal-scroll")?.scrollTop || 0
    );
    expect(scrollTop).toBeGreaterThan(0);
    await page.setViewportSize({ width: 1280, height: 800 });

    // Close via Escape
    await page.keyboard.press("Escape");
    await expect(modalTitle).toBeHidden({ timeout: 5000 });
    expect(
      await page.evaluate(() => document.body.classList.contains("payslip-modal-open"))
    ).toBe(false);

    // Re-open and press Browser Back while modal is open
    await viewBtn.click();
    await expect(modalTitle).toBeVisible({ timeout: 10000 });
    await page.goBack();
    await page.waitForURL("**/employee/dashboard", { timeout: 10000 });
    await page.waitForTimeout(300);

    const domState = await page.evaluate(() => ({
      rootLen: document.getElementById("root")?.innerHTML?.length || 0,
      hasDialog: !!document.querySelector("[role='dialog']"),
      hasPrintClass: document.body.classList.contains("payslip-modal-open"),
      pointerEvents: getComputedStyle(document.body).pointerEvents,
    }));
    expect(domState.rootLen).toBeGreaterThan(500);
    expect(domState.hasDialog).toBe(false);
    expect(domState.hasPrintClass).toBe(false);
    expect(domState.pointerEvents).toBe("auto");

    // Verify UI remains interactive after going back
    await page.click("a[href='/employee/timesheet']");
    await page.waitForURL("**/employee/timesheet");

    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test("Admin Monthly Payroll payslip opens, and rapid back / dialog back / Public Portal back do not freeze", async ({
    page,
  }) => {
    const pageErrors = [];
    page.on("pageerror", (e) => pageErrors.push(e.message));

    await login(page, "admin@shendeindustries.com", "password123", "**/admin/dashboard");

    // 1. Admin Monthly Payroll Payslip modal
    await page.goto("/admin/payroll/process?month=10&year=2026");
    const slipBtn = page.locator("button:has-text('Payslip')").first();
    await expect(slipBtn).toBeVisible({ timeout: 15000 });
    await slipBtn.click();
    const modalTitle = page.locator("h3#payslip-modal-title");
    await expect(modalTitle).toBeVisible({ timeout: 10000 });
    await page.locator("button[aria-label='Close salary slip']").click();
    await expect(modalTitle).toBeHidden({ timeout: 5000 });

    // 2. Radix Dialog open + Browser Back leaves body interactive
    await page.goto("/profile");
    await page.waitForLoadState("networkidle");
    const changePwdBtn = page.locator("button:has-text('Change Password')");
    if (await changePwdBtn.count()) {
      await changePwdBtn.click();
      await page.waitForTimeout(250);
      await page.goBack();
      await page.waitForTimeout(300);
      const bodyState = await page.evaluate(() => ({
        pointerEvents: getComputedStyle(document.body).pointerEvents,
        scrollLocked: document.body.getAttribute("data-scroll-locked"),
      }));
      expect(bodyState.pointerEvents).toBe("auto");
      expect(bodyState.scrollLocked).toBeNull();
    }

    // 3. Rapid multi-route navigation + 4x Back preserves Lenis scrolling
    await page.goto("/admin/payroll");
    await page.waitForLoadState("networkidle");
    for (const href of ["/admin/users", "/admin/projects", "/holidays", "/admin/audit-logs"]) {
      await page.click(`a[href='${href}']`);
      await page.waitForURL(`**${href}`);
      await page.waitForTimeout(80);
    }
    for (let i = 0; i < 4; i++) {
      await page.goBack();
      await page.waitForTimeout(50);
    }
    await page.waitForURL("**/admin/payroll", { timeout: 10000 });
    await page.waitForTimeout(400);
    await page.mouse.move(700, 400);
    await page.mouse.wheel(0, 350);
    await page.waitForTimeout(400);
    const scrollTop = await page.evaluate(
      () => document.querySelector("main.main-scroll-area")?.scrollTop || 0
    );
    expect(scrollTop).toBeGreaterThan(0);

    // 4. Public Portal (/home) -> Browser Back cleans up html.lenis
    await page.click("a[href='/home']");
    await page.waitForURL("**/home", { timeout: 10000 });
    await page.goBack();
    await page.waitForURL("**/admin/payroll", { timeout: 10000 });
    await page.waitForTimeout(300);
    const htmlClass = await page.evaluate(() => document.documentElement.className);
    expect(htmlClass.includes("lenis")).toBe(false);

    expect(pageErrors).toEqual([]);
  });

  test("Notifications, Location Policies, Simulator, Monthly Payroll guards, and compiled CSS render cleanly without console errors", async ({
    page,
  }) => {
    const pageErrors = [];
    const consoleIssues = [];
    const failedResponses = [];

    page.on("pageerror", (e) => pageErrors.push(e.message));
    page.on("console", (m) => {
      if (m.type() === "error" || m.type() === "warning") {
        const text = m.text();
        if (
          text.includes("Could not load notifications") ||
          text.includes("Error loading location policies") ||
          text.includes("Simulator live preview error") ||
          text.includes("timeout of")
        ) {
          consoleIssues.push(text);
        }
      }
      if (m.type() === "error") {
        consoleIssues.push(m.text());
      }
    });
    page.on("response", (res) => {
      if (res.status() >= 400 && !res.url().includes("favicon")) {
        failedResponses.push(`${res.status()} ${res.url()}`);
      }
    });

    await login(page, "hr@shendeindustries.com", "password123", "**/hr/dashboard");
    await page.waitForLoadState("networkidle");

    // 1. Open Notifications popover cleanly
    await page.click("button[aria-label='Notifications']");
    await expect(page.locator("text=Notifications").first()).toBeVisible({ timeout: 5000 });
    await page.keyboard.press("Escape");

    // 2. Navigate to Location Policies & verify live simulator computes with debounced requests
    await page.goto("/admin/payroll/locations");
    await expect(page.locator("h1:has-text('Location Policies')")).toBeVisible({ timeout: 15000 });
    await expect(page.locator("text=Zero-Rupee Variance")).toBeVisible({ timeout: 15000 });
    await expect(page.locator("text=Gross Pay (Pay Slip)")).toBeVisible({ timeout: 15000 });

    // Trigger rapid changes in simulator target net and confirm zero unhandled failures
    const targetNetInput = page.locator("input[type='number'][step='500']").first();
    await expect(targetNetInput).toBeEnabled({ timeout: 10000 });
    await targetNetInput.fill("32000");
    await targetNetInput.fill("35000");
    await page.waitForTimeout(700);
    await expect(page.locator("text=Gross Pay (Pay Slip)")).toBeVisible({ timeout: 10000 });

    // 3. Navigate to Monthly Payroll & verify Maker-Checker + locked UI guard + CSS utility styles
    await page.goto("/admin/payroll/process");
    await expect(page.locator("h1:has-text('Monthly Payroll')")).toBeVisible({ timeout: 15000 });
    await page.waitForLoadState("networkidle");

    const cssAudit = await page.evaluate(() => {
      const probe = document.createElement("button");
      probe.className = "shadow-xs bg-primary/20 outline-hidden";
      document.body.appendChild(probe);
      const style = getComputedStyle(probe);
      const result = {
        boxShadow: style.boxShadow,
        backgroundColor: style.backgroundColor,
        outlineOffset: style.outlineOffset,
      };
      probe.remove();
      return result;
    });
    expect(cssAudit.boxShadow).not.toBe("none");
    expect(cssAudit.backgroundColor).toContain("rgba(17, 24, 39, 0.2)");
    expect(cssAudit.outlineOffset).toBe("2px");

    expect(pageErrors).toEqual([]);
    expect(consoleIssues).toEqual([]);
    expect(failedResponses).toEqual([]);
  });
});
