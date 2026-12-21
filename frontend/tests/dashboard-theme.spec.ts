import { test, expect, type Page } from "@playwright/test";

// Deterministic UI fixtures; never call market-data or paid AI providers.
const expiry = "2026-12-18";
const categories = ["highest_premium", "expensive_calls", "expensive_puts"];
const eligibility = Object.fromEntries(categories.map(key => [key, { eligible: true, reasons: [] }]));
const row = {
  ticker: "SPY", spot: 600, expiry, call_strike: 600, put_strike: 600,
  call_bid: 10, call_ask: 11, call_mid: 10.5, put_bid: 9, put_ask: 10, put_mid: 9.5,
  call_iv: .24, put_iv: .25, hv_20: .2, call_premium: 1.2, put_premium: 1.25,
  avg_premium: 1.225, call_efficiency: 1, put_efficiency: 1, beta: 1, pct_change_5d: 1.5,
  rank_score: 1.2, call_rank_score: 1.2, put_rank_score: 1.25,
  quality: { eligibility, flags: [], legs: {}, scanned_at: "2026-11-13T21:00:00Z" },
};
const prices = Array.from({ length: 101 }, (_, i) => 500 + i * 2);
const weights = prices.map(p => Math.exp(-.5 * ((p - 600) / 25) ** 2));
const area = weights.reduce((sum, w) => sum + w * 2, 0);
let cumulative = 0;
const prediction = {
  data: {
    Price: Object.fromEntries(prices.map((p, i) => [i, p])),
    PDF: Object.fromEntries(weights.map((w, i) => [i, w / area])),
    CDF: Object.fromEntries(weights.map((w, i) => [i, cumulative += w * 2 / area])),
  },
  meta: { ticker: "SPY", mode: "forecast", obs_date: "2026-11-13", obs_date_from: "2026-11-09", obs_date_to: "2026-11-13", target_date: expiry, expiry_used: expiry, days_forward: 35, days_averaged: 5, spot: 600, spot_source: "massive_daily_unadjusted" },
  iv_smile: { raw_strikes: [550, 600, 650], raw_iv: [.26, .22, .25], smooth_strikes: [550, 600, 650], smooth_iv: [.26, .22, .25], n_strikes: 3 },
  greeks: { strikes: [550, 600, 650], delta: [.9, .5, .1], gamma: [.01, .04, .01], theta: [-.05, -.1, -.05], vega: [.2, .4, .2] },
};

async function fixtures(page: Page, theme: string) {
  await page.addInitScript((mode) => {
    localStorage.setItem("decay_theme", mode);
    localStorage.setItem("decay_tutorial_seen", "true");
    localStorage.setItem("dacey_open", "0");
  }, theme);
  await page.route("**/*", async route => {
    const path = new URL(route.request().url()).pathname;
    const payloads: Record<string, unknown> = {
      "/app-defaults": { today: "2026-11-16", latest_data_date: "2026-11-13", earliest_data_date: "2025-01-02", prediction: { ticker: "SPY", obs_date_from: "2026-11-09", obs_date_to: "2026-11-13", target_date: expiry, risk_free_rate: .04, solver: "brent", kernel_smooth: true }, timeline: { min_date: "2026-08-01", max_date: "2027-05-01" }, theta: { top: 100, hv_days: 20, expiries: [{ expiry, name: "December monthly", days_forward: 32 }] }, sample_queries: ["What are the top theta plays right now?"] },
      "/data-health": { status: "recent", options: { rows: 123925466, first_date: "2025-01-02", latest_date: "2026-11-13", age_calendar_days: 3, unverified_weekday_gaps: [] }, theta_scans: [], warnings: [], coverage_basis: "Fixture" },
      "/theta-expiries": { expiries: [{ expiry, last_scanned: "2026-11-13T21:00:00Z", tickers_scanned: 2 }] },
      "/theta-plays": { ...Object.fromEntries(categories.map(key => [key, [row, { ...row, ticker: "AAPL", pct_change_5d: -1.2 }]])), expiry, scanned_at: "2026-11-13T21:00:00Z", hv_days: 20, quality_counts: Object.fromEntries(categories.map(key => [key, { eligible: 2, total: 2 }])) },
      "/ai-access/config": { configured: false, client_id: "" },
    };
    if (path in payloads) return route.fulfill({ json: payloads[path] });
    if (path === "/predict-stream") return route.fulfill({ contentType: "text/event-stream", body: `data: ${JSON.stringify({ done: true, progress: 100, result: prediction })}\n\n` });
    if (["/chat", "/market-context", "/ai-access/status", "/heatmap-stream"].includes(path)) return route.fulfill({ status: 401, json: { detail: "Sign in required" } });
    if (route.request().resourceType() === "fetch" || route.request().resourceType() === "xhr") return route.abort();
    return route.continue();
  });
}

async function noOverflow(page: Page) {
  expect(await page.locator(".app-main").evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
}

for (const theme of ["dark", "light"]) {
  for (const width of [1440, 768, 375, 320]) {
    test(`${theme} dashboard at ${width}px`, async ({ page }, info) => {
      const errors: string[] = [];
      page.on("pageerror", error => errors.push(error.message));
      await page.setViewportSize({ width, height: 1000 });
      await fixtures(page, theme);
      await page.goto("/app/theta-plays");
      await expect(page.getByRole("heading", { name: "Theta Plays", exact: true })).toBeVisible();
      await expect(page.locator(".theta-ticker")).toHaveCount(2);
      await page.getByRole("button", { name: "Rich Puts", exact: true }).click();
      await expect(page.getByRole("button", { name: "Rich Puts", exact: true })).toHaveAttribute("aria-pressed", "true");
      await page.getByRole("columnheader", { name: "Ticker" }).click();
      await expect(page.getByRole("columnheader", { name: "Ticker" })).toHaveAttribute("aria-sort", "descending");
      await page.getByRole("button", { name: "Review SPY candidate" }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await page.getByRole("button", { name: "Close details" }).click();
      await noOverflow(page);
      await page.screenshot({ path: info.outputPath("theta.png") });
      await page.getByRole("link", { name: /Predictions/ }).click();
      await expect(page.getByRole("heading", { name: "Predicted Range", exact: true })).toBeVisible();
      await expect(page.locator("canvas")).toHaveCount(4);
      await expect(page.getByText("Observe: Nov 9, 2026 to Nov 13, 2026", { exact: true })).toBeVisible();
      await expect(page.getByText(/^Target: Dec 18, 2026 \((prediction|backtest)\)$/)).toBeVisible();
      await noOverflow(page);
      await page.screenshot({ path: info.outputPath("prediction.png") });
      await page.getByRole("button", { name: "Ask Dacey", exact: true }).click();
      await expect(page.getByRole("textbox", { name: "Message Dacey" })).toBeVisible();
      await page.getByRole("button", { name: "Close Dacey", exact: true }).click();
      await expect(page.locator("#dacey-panel")).toHaveCount(0);
      expect(errors).toEqual([]);
    });
  }
}

test("Google sign-in explains credits and displays the account limits", async ({ page }) => {
  await fixtures(page, "dark");
  await page.route("**/ai-access/config", route => route.fulfill({
    json: { configured: true, client_id: "test-client" },
  }));
  await page.route("https://accounts.google.com/gsi/client", route => route.fulfill({
    contentType: "application/javascript",
    body: `let callback;
      window.google = { accounts: { id: {
        initialize(options) { callback = options.callback; },
        renderButton(target) {
          const button = document.createElement("button");
          button.textContent = "Continue with Google";
          button.onclick = () => callback({ credential: "test-credential" });
          target.append(button);
        }
      } } };`,
  }));
  await page.route("**/ai-access/status", route => {
    expect(route.request().headers().authorization).toBe("Bearer test-credential");
    return route.fulfill({ json: {
      user: { email: "reader@example.com", expires_at: Math.floor(Date.now() / 1000) + 3600 },
      usage: {
        your_daily_requests: 2, your_monthly_requests: 4, your_reported_total_tokens: 10,
        daily_requests: 5, monthly_requests: 9,
        limits: { per_user_daily: 100, per_user_monthly: 200, daily: 100, monthly: 200, per_minute: 4 },
      },
    } });
  });
  await page.goto("/app/predictions");
  await page.getByRole("button", { name: "Credits", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Credits" });
  await expect(dialog).toContainText("Decay And Conquer uses option prices");
  await expect(dialog).toContainText("shared site allowance");
  await expect(dialog).toContainText("Monthly credits reset at midnight UTC on the first of the month.");
  await dialog.getByRole("button", { name: "Continue with Google" }).click();
  await expect(dialog).toContainText("reader@example.com");
  await expect(dialog).toContainText("95 credits left today");
  await expect(dialog.getByRole("definition").first()).toHaveText("2 / 100");
  await expect(dialog).toContainText("Your per-minute limit is 4 requests");
  await expect(dialog).toContainText("5 / 100");
});

test("Escape closes Dacey and returns focus to its launcher", async ({ page }) => {
  await fixtures(page, "dark");
  await page.goto("/app/predictions");
  const launcher = page.getByRole("button", { name: "Ask Dacey", exact: true });
  await launcher.click();
  await page.getByRole("textbox", { name: "Message Dacey" }).press("Escape");
  await expect(launcher).toHaveAttribute("aria-expanded", "false");
  await expect(launcher).toBeFocused();
});

test("chart colors follow the theme immediately and theme survives navigation", async ({ page }) => {
  await fixtures(page, "dark");
  await page.goto("/app/predictions");
  await expect(page.locator("canvas")).toHaveCount(4);
  const pixels = async (mode: "dark" | "light") => page.locator("canvas").first().evaluate((canvas: HTMLCanvasElement, theme) => {
    const data = canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height).data;
    let count = 0;
    for (let i = 0; i < data.length; i += 4) {
      const [r, g, b, a] = data.slice(i, i + 4);
      if (a > 200 && (theme === "dark" ? r >= 100 && r < 150 && g >= 145 && g < 190 && b > 230 : r < 80 && g < 140 && b > 170)) count++;
    }
    return count;
  }, mode);
  await expect.poll(() => pixels("dark")).toBeGreaterThan(100);
  await page.getByRole("button", { name: "Light mode", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect.poll(() => pixels("light")).toBeGreaterThan(100);
  await expect.poll(() => pixels("dark")).toBeLessThan(20);
  expect(await page.evaluate(() => localStorage.getItem("decay_theme"))).toBe("light");
  await page.getByRole("link", { name: /Theta Plays/ }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Dark mode", exact: true }).click();
  await page.getByRole("link", { name: /Predictions/ }).click();
  await expect.poll(() => pixels("dark")).toBeGreaterThan(100);
});
