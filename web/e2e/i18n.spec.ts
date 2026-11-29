import { expect, test } from "@playwright/test";
import { DICTS } from "../lib/i18n";

// The English | اردو switch: whole interface, right-to-left layout, persistence, and a complete Urdu dictionary.
const html = (page: import("@playwright/test").Page) => page.locator("html");

test("Urdu dictionary has every English key with the same shape (tsc enforces it too)", () => {
  const walk = (a: unknown, b: unknown, path: string): string[] => {
    if (typeof a === "function") return typeof b === "function" ? [] : [path];
    if (Array.isArray(a)) return Array.isArray(b) && b.length === a.length ? [] : [path];
    if (a && typeof a === "object") {
      if (!b || typeof b !== "object") return [path];
      // open maps (quality, styles, known…) may be empty in English; only fixed keys must match
      return Object.keys(a as object).flatMap(k => walk((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k], `${path}.${k}`));
    }
    return typeof b === "string" && b.length > 0 ? [] : [path];
  };
  expect(walk(DICTS.en, DICTS.ur, "t")).toEqual([]);
});

test("switching to Urdu flips the whole site to right-to-left, persists, and switching back restores English", async ({ page }) => {
  const errors: string[] = []; page.on("pageerror", e => errors.push(e.message));
  await page.goto("/");
  await expect(html(page)).toHaveAttribute("lang", "en");
  await page.getByRole("radio", { name: "اردو" }).click();
  await expect(html(page)).toHaveAttribute("lang", "ur");
  await expect(html(page)).toHaveAttribute("dir", "rtl");
  const nav = page.getByRole("navigation", { name: "مرکزی" });
  await expect(nav.getByRole("link", { name: "اسٹوڈیو" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "کئی آوازیں" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "اسکرپٹ" })).toBeVisible();
  await expect(page.getByRole("button", { name: "آواز بنائیں", exact: true })).toBeVisible();
  // quality presets from the backend show in Urdu but keep their API value
  await expect(page.locator('main select option[value="Final"]').first()).toHaveText("فائنل — بہترین معیار");
  await expect(page).toHaveTitle("وائس کلونر");

  await page.reload();                                                                    // persists across reloads…
  await expect(html(page)).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("navigation", { name: "مرکزی" }).getByRole("link", { name: "اسٹوڈیو" })).toBeVisible();
  await page.getByRole("navigation", { name: "مرکزی" }).getByRole("link", { name: "رہنمائی" }).click();   // …and navigation
  await expect(page.getByRole("heading", { name: "رہنمائی", level: 1 })).toBeVisible();
  await expect(page.getByRole("heading", { name: /بیک اینڈ شروع کریں/, level: 2 })).toBeVisible();
  await expect(page.getByRole("link", { name: /Google Colab میں کھولیں/ })).toBeVisible();
  await expect(page.locator("#start pre").first()).toHaveAttribute("dir", "ltr");          // commands stay left-to-right
  await expect(page).toHaveTitle("رہنمائی · وائس کلونر");

  await page.getByRole("radio", { name: "English" }).click();
  await expect(html(page)).toHaveAttribute("lang", "en");
  await expect(html(page)).toHaveAttribute("dir", "ltr");
  await expect(page.getByRole("heading", { name: "Guide", level: 1 })).toBeVisible();
  await page.reload();
  await expect(html(page)).toHaveAttribute("dir", "ltr");
  expect(errors).toEqual([]);
});

test("?lang=ur switches once, is saved, and is removed from the address", async ({ page }) => {
  await page.goto("/multi?lang=ur");
  await expect(html(page)).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("heading", { name: "کئی آوازیں", level: 1 })).toBeVisible();
  await expect(page.getByRole("tab", { name: /باری باری/ })).toBeVisible();
  await expect(page).toHaveURL(/\/multi$/);
  expect(await page.evaluate(() => localStorage.getItem("voice-cloner.lang"))).toBe("ur");
  await page.goto("/settings?lang=en");
  await expect(html(page)).toHaveAttribute("dir", "ltr");
});

test("every page renders in Urdu without errors, with no English nav left", async ({ page }) => {
  const errors: string[] = []; page.on("pageerror", e => errors.push(`${page.url()}: ${e.message}`));
  await page.addInitScript(() => localStorage.setItem("voice-cloner.lang", "ur"));
  for (const path of ["/", "/guide", "/voices", "/multi", "/captures", "/live", "/compare", "/train", "/history", "/assistant", "/settings"]) {
    await page.goto(path);
    await expect(html(page)).toHaveAttribute("dir", "rtl");
    await expect(page.getByRole("navigation", { name: "مرکزی" }).getByRole("link", { name: "سیٹنگز" })).toBeVisible();
  }
  expect(errors).toEqual([]);
});

test("Urdu: the advanced panel shows Urdu labels for known controls but still sends the API keys", async ({ page, request }) => {
  const status = await (await request.get("http://127.0.0.1:8000/api/status")).json();
  test.skip(status.advanced?.takes?.label !== "Takes per sentence", "backend advanced labels changed");
  await page.addInitScript(() => localStorage.setItem("voice-cloner.lang", "ur"));
  await page.goto("/");
  const panel = page.getByTestId("advanced-panel");
  await panel.getByText("ایڈوانسڈ کلوننگ").click();
  await panel.getByLabel("ہر جملے کی کوششیں (takes)", { exact: true }).fill("2");
  await page.getByLabel("اسکرپٹ", { exact: true }).fill("پہلا جملہ یہاں ہے۔");
  const req = page.waitForRequest(r => r.url().endsWith("/api/generate") && r.method() === "POST");
  await page.getByRole("button", { name: "آواز بنائیں", exact: true }).click();
  const body = (await req).postDataJSON();
  expect(body.advanced).toEqual({ takes: 2 });
  expect(body.quality).toBe("Final");
});
