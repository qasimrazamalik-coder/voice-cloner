import { expect, test } from "@playwright/test";
import { createVoice } from "./helpers";

const SCRIPT = "پہلا جملہ یہاں ہے۔\n\nدوسرا جملہ یہاں ہے۔";

test.beforeAll(async ({ browser }) => {
  const page = await browser.newPage(); await createVoice(page); await page.close();
});

test("render, see the waveform and per-sentence bands, retake a part", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Script", { exact: true }).fill(SCRIPT);
  await page.getByRole("button", { name: "Render", exact: true }).click();
  const wave = page.getByTestId("waveform");
  await expect(wave).toBeVisible();
  const bands = wave.getByRole("button", { name: /^Part \d/ });
  await expect(bands).toHaveCount(2);
  await expect(wave.getByText("Waveform unavailable")).toHaveCount(0);            // the audio decoded and the canvas was drawn
  // the canvas actually has pixels
  const drawn = await wave.locator("canvas").evaluate((c: HTMLCanvasElement) => c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data.some((v, i) => i % 4 === 3 && v > 0));
  expect(drawn).toBe(true);
  // judges are faked by the stub server: part 1 strong, part 2 weak. The weak one shows what the judge heard and a red band.
  await expect(page.getByTestId("heard")).toHaveCount(1);
  const edge = (i: number) => bands.nth(i).evaluate(e => getComputedStyle(e).borderTopColor);
  expect(await edge(0)).not.toBe(await edge(1));
  expect(await edge(1)).toBe("rgb(229, 115, 107)");                                  // --color-bad
  await bands.nth(1).click();
  await expect(bands.nth(1)).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: /Re-record part 2/ }).click();
  await expect(page.getByRole("button", { name: /Re-record part 2/ })).toBeEnabled();
  await expect(page.getByRole("alert").filter({ hasText: /\S/ })).toHaveCount(0);       // Next adds an empty route announcer; only real messages count
});

test("script draft survives a reload and can be restored", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Script", { exact: true }).fill("مسودہ جو محفوظ ہونا چاہیے");
  await page.waitForTimeout(1200);                                                   // autosave waits ~0.8 s after typing stops
  await page.reload();
  const restore = page.getByRole("button", { name: /Restore saved draft/ });
  await expect(restore).toBeVisible();
  await restore.click();
  await expect(page.getByLabel("Script", { exact: true })).toHaveValue("مسودہ جو محفوظ ہونا چاہیے");
});

test("compare renders both sides with scores", async ({ page }) => {
  await page.goto("/compare");
  await page.getByLabel("Text to compare").fill("ایک جملہ۔ دوسرا جملہ۔");
  await page.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(page.getByTestId("summary")).toHaveCount(2);
  await expect(page.getByLabel("A audio")).toBeVisible();
  await expect(page.getByLabel("B audio")).toBeVisible();
});

test("every request carries this browser's session id, and the API key once saved", async ({ page }) => {
  const seen: Record<string, string | undefined>[] = [];
  page.on("request", r => { if (r.url().includes(":8000/api/status")) seen.push(r.headers()); });
  await page.goto("/settings");
  await page.getByLabel("API key").fill("secret-key-123");
  await page.getByRole("button", { name: "Save key" }).click();
  await expect.poll(() => seen.some(h => h["x-api-key"] === "secret-key-123")).toBe(true);
  expect(seen.every(h => !!h["x-session"])).toBe(true);
  await page.getByLabel("API key").fill("");
  await page.getByRole("button", { name: "Save key" }).click();                       // leave no key behind for later tests
});

test("keyboard: skip link reaches the main content", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to content" });
  await expect(skip).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#main$/);
});
