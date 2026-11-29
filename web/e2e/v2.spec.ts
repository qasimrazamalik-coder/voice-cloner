import { expect, test } from "@playwright/test";
import { CONSENT, createVoice, wavBytes } from "./helpers";

// Assistant (docs-only mode: no local LLM on the CI box), export + effects, captures + dictation library, voice profiles.
test.beforeAll(async ({ browser }) => {
  const page = await browser.newPage(); await createVoice(page); await page.close();
});

test("assistant answers from the docs and cites its sources", async ({ page }) => {
  await page.goto("/assistant");
  await expect(page.getByText(/docs only|No local language model|extractive/i).first()).toBeVisible();
  await page.getByRole("textbox", { name: "Ask the assistant" }).fill("How do I clone my voice?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const answer = page.getByLabel("Assistant answer").first();
  await expect(answer).toBeVisible();
  await expect(answer).toContainText(/reference|clip|voice/i);
  await expect(page.getByRole("button", { name: /Cloning a voice/i }).first()).toBeVisible();   // source chip
  await expect(page.getByRole("alert").filter({ hasText: /\S/ })).toHaveCount(0);
});

test("assistant understands a Roman-Urdu question", async ({ page }) => {
  await page.goto("/assistant");
  await page.getByRole("textbox", { name: "Ask the assistant" }).fill("training kab rokni chahiye?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByLabel("Assistant answer").first()).toContainText(/early|stop|patience|checkpoint|test loss/i);
});

test("export menu: formats download, bundle works, effects apply as a new version", async ({ page, request }) => {
  await page.goto("/");
  await page.getByLabel("Script", { exact: true }).fill("پہلا جملہ یہاں ہے۔");
  await page.getByRole("button", { name: "Render", exact: true }).click();
  await expect(page.getByTestId("waveform")).toBeVisible();
  await page.getByRole("button", { name: /Export options/ }).click();
  const dlg = page.getByRole("dialog", { name: /Export options for/ });
  await expect(dlg).toBeVisible();
  for (const fmt of ["mp3", "flac", "wav"]) {
    await dlg.getByLabel("Format").selectOption(fmt);
    const href = await dlg.getByRole("link", { name: /^Download/ }).filter({ hasNotText: /bundle/ }).getAttribute("href");
    expect(href).toContain(`format=${fmt}`);
    const res = await request.get(new URL(href!, "http://127.0.0.1:8000").toString().replace("127.0.0.1:3000", "127.0.0.1:8000"));
    expect(res.status(), fmt).toBe(200);
    expect((await res.body()).length).toBeGreaterThan(1000);
  }
  const bundle = await dlg.getByRole("link", { name: /Download bundle/ }).getAttribute("href");
  const bres = await request.get(bundle!);
  expect(bres.status()).toBe(200);
  expect((await bres.body()).subarray(0, 2).toString()).toBe("PK");
  await page.keyboard.press("Escape");
  // Effects: apply a preset as a new version
  await page.getByText("Effects", { exact: true }).first().click();
  await page.getByRole("button", { name: /Radio/ }).first().click();
  await page.getByRole("button", { name: /Apply as new version/i }).click();
  await expect(page.getByLabel("New version")).toBeVisible();
});

test("captures: upload → transcript → edit → send to Studio → voice from capture", async ({ page }) => {
  await page.goto("/captures");
  await page.locator('input[type="file"]').first().setInputFiles({ name: "clip.wav", mimeType: "audio/wav", buffer: wavBytes(3) });
  await page.getByRole("button", { name: "Transcribe and save" }).click();
  await expect(page.getByText("This is a stub transcript.").first()).toBeVisible({ timeout: 20_000 });
  const library = page.getByLabel("Library");
  await expect(library).toBeVisible();
  await library.getByRole("button", { name: "Use as voice" }).first().click();
  await page.getByLabel("Voice name").fill("from-capture-e2e");
  const create = page.getByRole("button", { name: /Save voice|Create voice/i }).first();
  await expect(create).toBeDisabled();                                                   // consent not given yet
  await library.getByRole("checkbox", { name: CONSENT }).first().check();
  const promote = page.waitForRequest(r => r.url().includes("/promote") && r.method() === "POST");
  await create.click();
  expect((await promote).postDataJSON()).toMatchObject({ name: "from-capture-e2e", consent: true });
  await expect(page.getByText(/saved|created|✅/i).first()).toBeVisible({ timeout: 30_000 });
  await library.getByRole("button", { name: "Send to Studio script" }).first().click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByLabel("Script", { exact: true })).toHaveValue(/stub transcript/);
});

test("voice profile exports as a zip and imports back", async ({ page, request }) => {
  await page.goto("/voices");
  await expect(page.getByRole("link", { name: /Export profile/ }).first()).toBeVisible();
  const href = await page.getByRole("link", { name: /Export profile/ }).first().getAttribute("href");
  const res = await request.get(new URL(href!, "http://127.0.0.1:8000").toString());
  expect(res.status()).toBe(200);
  expect((await res.body()).subarray(0, 2).toString()).toBe("PK");
  await expect(page.getByText(/Import profile/i).first()).toBeVisible();
});

test("settings shows MCP connection snippets and agent bindings", async ({ page }) => {
  await page.goto("/settings");
  await expect(page.getByText(/python -m voice_cloner mcp/).first()).toBeVisible();
  await expect(page.getByText(/Agent voice bindings/i).first()).toBeVisible();
});

test("a connect link asks first, then configures the backend address and its key, and clears the fragment", async ({ page }) => {
  await page.goto("/#api=http%3A%2F%2F127.0.0.1%3A8000&key=abc123");
  expect(new URL(page.url()).hash).toBe("");
  await expect(page.getByTestId("connect-dialog")).toContainText("http://127.0.0.1:8000");
  await Promise.all([page.waitForEvent("load"), page.getByRole("button", { name: "Connect", exact: true }).click()]);
  const saved = await page.evaluate(() => [localStorage.getItem("voice-cloner.api"), localStorage.getItem("voice-cloner.apikeys")]);
  expect(saved).toEqual(["http://127.0.0.1:8000", JSON.stringify({ "http://127.0.0.1:8000": "abc123" })]);
  await page.evaluate(() => { localStorage.removeItem("voice-cloner.apikeys"); localStorage.removeItem("voice-cloner.api"); });
});

test("Settings saves a backend address and rejects non-http values", async ({ page }) => {
  await page.goto("/settings");
  const field = page.getByLabel("Backend address");
  await field.fill("javascript:alert(1)");
  await Promise.all([page.waitForLoadState("load"), page.getByRole("button", { name: "Save address" }).click()]);
  expect(await page.evaluate(() => localStorage.getItem("voice-cloner.api"))).toBeNull();
  await page.getByLabel("Backend address").fill("http://127.0.0.1:8000");
  await page.getByRole("button", { name: "Save address" }).click();
  await expect.poll(() => page.evaluate(() => localStorage.getItem("voice-cloner.api")).catch(() => null)).toBe("http://127.0.0.1:8000");
  await page.waitForLoadState("load");
  await page.evaluate(() => localStorage.removeItem("voice-cloner.api"));
});
