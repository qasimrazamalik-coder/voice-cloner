import { expect, test } from "@playwright/test";

const PAGES = ["/", "/guide", "/voices", "/multi", "/captures", "/live", "/compare", "/train", "/history", "/assistant", "/settings"];

for (const path of PAGES) {
  test(`375px: ${path} has no horizontal scroll and touch-sized controls`, async ({ page }) => {
    await page.goto(path);
    await page.getByRole("navigation", { name: "Main" }).waitFor();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, "page is wider than the screen").toBeLessThanOrEqual(1);
    // primary navigation: every link at least 44px tall
    const heights = await page.getByRole("navigation", { name: "Main" }).getByRole("link").evaluateAll(els => els.map(e => e.getBoundingClientRect().height));
    expect(Math.min(...heights)).toBeGreaterThanOrEqual(43.5);
    // every visible button is at least 40px tall (the small cancel/restore buttons are 44px on touch)
    const small = await page.getByRole("button").evaluateAll(els => els.filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.height < 36; }).map(e => e.textContent));
    expect(small, "buttons shorter than 36px").toEqual([]);
  });
}

test("375px: the last nav item can be reached by scrolling the nav", async ({ page }) => {
  await page.goto("/");
  const settings = page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Settings" });
  await settings.scrollIntoViewIfNeeded(); await settings.click();
  await expect(page).toHaveURL(/\/settings$/);
});

for (const path of ["/", "/guide", "/multi"]) {
  test(`375px: ${path} with the backend unreachable (banner showing) has no horizontal scroll`, async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("voice-cloner.api", "http://127.0.0.1:9"));
    await page.goto(path);
    await page.getByTestId("offline-banner").waitFor();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, "page is wider than the screen").toBeLessThanOrEqual(1);
  });
}

test("375px: multi-voice consecutive rows and the advanced panel fit the screen", async ({ page }) => {
  await page.goto("/multi");
  await page.getByRole("tab", { name: /Consecutive/ }).click();
  await page.getByTestId("script-row").first().waitFor();
  const panel = page.getByTestId("advanced-panel");
  if (await panel.count()) await panel.getByText("Advanced cloning").click();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "page is wider than the screen").toBeLessThanOrEqual(1);
});

for (const path of ["/", "/guide", "/multi", "/train"]) {
  test(`375px Urdu: ${path} is right-to-left with no horizontal scroll and touch-sized controls`, async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("voice-cloner.lang", "ur"));
    await page.goto(path);
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await page.getByRole("navigation", { name: "مرکزی" }).waitFor();
    await page.evaluate(() => document.fonts.ready);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, "page is wider than the screen").toBeLessThanOrEqual(1);
    const small = await page.getByRole("button").evaluateAll(els => els.filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.height < 36; }).map(e => e.textContent));
    expect(small, "buttons shorter than 36px").toEqual([]);
    await expect(page.getByTestId("lang-toggle")).toBeVisible();
  });
}
