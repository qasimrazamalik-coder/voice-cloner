import { expect, Page, test } from "@playwright/test";
import { createVoice } from "./helpers";

// Guide, connection pill + offline banner, Advanced cloning panel, Advanced training settings, Multi-voice.
// The stub backend seeds two voices (stub-ali, stub-sara) for the multi-voice flows.
const API = "http://127.0.0.1:8000";
const DEAD = "http://127.0.0.1:9";                      // nothing listens here: the studio must behave as "not connected"
const CORS = { "access-control-allow-origin": "*", "content-type": "application/json" };

const offline = (page: Page) => page.addInitScript(dead => localStorage.setItem("voice-cloner.api", dead), DEAD);
const json = (body: unknown) => ({ status: 200, headers: CORS, body: JSON.stringify(body) });

test.beforeAll(async ({ browser }) => {
  const page = await browser.newPage(); await createVoice(page); await page.close();
});

// ---------- Guide ----------
test("guide renders with the Colab button, copyable commands and a working table of contents — even with no backend", async ({ page }) => {
  const errors: string[] = []; page.on("pageerror", e => errors.push(e.message));
  await offline(page);
  await page.goto("/guide");
  await expect(page.getByRole("heading", { name: "Guide", level: 1 })).toBeVisible();
  const colab = page.getByRole("link", { name: /Open in Google Colab/ });
  await expect(colab).toHaveAttribute("href", "https://colab.research.google.com/github/qasimrazamalik-coder/voice-cloner/blob/main/notebooks/Voice_Cloner_Colab.ipynb");
  const toc = page.getByRole("navigation", { name: "On this page" });
  await expect(toc.getByRole("link")).toHaveCount(12);
  for (const h of ["Start the backend", "Create a voice", "Multi-voice", "Fine-tuning", "Troubleshooting", "Privacy and consent", "Staying safe"])
    await expect(page.getByRole("heading", { name: new RegExp(h), level: 2 })).toBeVisible();
  await expect(page.locator("#start").getByText("python -m voice_cloner api --open", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Copy command: start the backend/ })).toBeVisible();
  await toc.getByRole("link", { name: /Troubleshooting/ }).click();
  await expect(page).toHaveURL(/#trouble$/);
  expect(errors).toEqual([]);
});

// ---------- Connection pill + banner ----------
test("status pill shows Connected against the stub API and no offline banner", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("conn-pill")).toContainText(/^Connected/);
  await expect(page.getByTestId("offline-banner")).toHaveCount(0);
});

test("unreachable API: pill says Not connected, banner links to the guide and settings, and can be dismissed", async ({ page }) => {
  await offline(page);
  await page.goto("/");
  await expect(page.getByTestId("conn-pill")).toContainText("Not connected");
  const banner = page.getByTestId("offline-banner");
  await expect(banner).toContainText("Backend not connected — start it on Colab or your PC");
  await expect(banner).toContainText(/can’t reach the address saved/);              // an address is saved, so this isn't treated as a first visit
  await banner.getByRole("link", { name: "Open guide" }).click();
  await expect(page).toHaveURL(/\/guide#start$/);
  await expect(page.getByRole("heading", { name: /Start the backend/ })).toBeVisible();
  await page.getByTestId("offline-banner").getByRole("link", { name: "Set address" }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await page.getByRole("button", { name: "Dismiss connection notice" }).click();
  await expect(page.getByTestId("offline-banner")).toHaveCount(0);
  await page.reload();                                                                   // stays dismissed for this session
  await expect(page.getByTestId("conn-pill")).toContainText("Not connected");
  await expect(page.getByTestId("offline-banner")).toHaveCount(0);
});

test("first visit (no saved address, nothing answering): the banner points newcomers to the guide", async ({ page }) => {
  await page.route(`${API}/api/**`, r => r.abort("connectionrefused"));
  await page.goto("/");
  await expect(page.getByTestId("offline-banner")).toContainText(/New here\?/);
  await expect(page.getByTestId("offline-banner").getByRole("link", { name: "Open guide" })).toHaveAttribute("href", "/guide#start");
  await expect(page).toHaveURL(/\/$/);                                                  // no automatic redirect
});

test("every page loads without uncaught errors or endless spinners when the API is unreachable", async ({ page }) => {
  const errors: string[] = []; page.on("pageerror", e => errors.push(`${page.url()}: ${e.message}`));
  await offline(page);
  for (const path of ["/", "/guide", "/voices", "/multi", "/captures", "/live", "/compare", "/train", "/history", "/assistant", "/settings"]) {
    await page.goto(path);
    await expect(page.getByTestId("conn-pill")).toContainText("Not connected");
    await expect(page.getByText(/^(Loading history…|Loading your captures…|Checking the assistant…|Connecting to the backend…)$/)).toHaveCount(0);
  }
  expect(errors).toEqual([]);
});

// ---------- Advanced cloning ----------
test("Advanced cloning panel is generated from status and sends only changed values", async ({ page, request }) => {
  const status = await (await request.get(`${API}/api/status`)).json();
  test.skip(!status.advanced, "backend has no `advanced` in /api/status yet");
  const [key, spec] = Object.entries(status.advanced as Record<string, { type?: string; min: number; max: number; label: string; default: unknown }>)
    .find(([, sp]) => sp.type !== "bool" && typeof sp.default !== "boolean")!;
  await page.goto("/");
  await page.getByLabel("Script", { exact: true }).fill("پہلا جملہ یہاں ہے۔");
  // unchanged → no `advanced` in the body
  let req = page.waitForRequest(r => r.url().endsWith("/api/generate") && r.method() === "POST");
  await page.getByRole("button", { name: "Render", exact: true }).click();
  expect((await req).postDataJSON()).not.toHaveProperty("advanced");
  await expect(page.getByTestId("waveform")).toBeVisible();

  const panel = page.getByTestId("advanced-panel");
  await panel.getByText("Advanced cloning").click();
  for (const sp of Object.values(status.advanced as Record<string, { label: string }>)) await expect(panel.getByLabel(sp.label, { exact: true })).toBeVisible();
  const value = spec.max;
  await panel.getByLabel(spec.label, { exact: true }).fill(String(value));
  await expect(panel.getByText("1 changed")).toBeVisible();
  req = page.waitForRequest(r => r.url().endsWith("/api/generate") && r.method() === "POST");
  await page.getByRole("button", { name: "Render", exact: true }).click();
  expect((await req).postDataJSON().advanced).toEqual({ [key]: value });
  await expect(page.getByRole("alert").filter({ hasText: /\S/ })).toHaveCount(0);       // the backend accepted it
  // persisted in this browser
  await page.reload();
  await expect(page.getByTestId("advanced-panel")).toContainText("1 changed");
});

test("Advanced cloning panel is hidden on a backend that doesn't describe it", async ({ page }) => {
  await page.route(`${API}/api/status`, async route => {
    const res = await route.fetch(); const body = await res.json(); delete body.advanced;
    await route.fulfill({ response: res, json: body });
  });
  await page.goto("/");
  await expect(page.getByTestId("conn-pill")).toContainText(/^Connected/);
  await expect(page.getByTestId("advanced-panel")).toHaveCount(0);
});

// ---------- Advanced training ----------
test("advanced training settings are sent in the /api/train body", async ({ page }) => {
  await page.route(`${API}/api/status`, async route => {
    const res = await route.fetch(); const body = await res.json(); body.datasets = ["e2e-ds"];
    await route.fulfill({ response: res, json: body });
  });
  await page.route(`${API}/api/datasets/e2e-ds/clips`, r => r.fulfill(json({ summary: "1 clip", clips: [{ id: "c1", sec: 4.2, text: "ایک جملہ" }] })));
  await page.route(`${API}/api/datasets/e2e-ds/flags`, r => r.fulfill(json({ total: 1, flagged: 0, clips: [] })));
  await page.route(/\/api\/train\/estimate/, r => r.fulfill(json({ data_minutes: 0.1, clips: 1, warnings: [], sec_per_step: null, eta_minutes: null, eta_note: "no estimate on the stub" })));
  let body: Record<string, unknown> | null = null;
  await page.route(`${API}/api/train`, r => { body = r.request().postDataJSON(); return r.fulfill(json({ job_id: "e2e-train" })); });

  await page.goto("/train");
  await page.locator("select", { has: page.locator("option", { hasText: "Open an existing dataset…" }) }).selectOption("e2e-ds");
  await page.getByText("Advanced training settings").click();
  await page.getByLabel("LoRA alpha").focus(); await page.keyboard.press("ArrowRight");         // 64 → 68
  await page.getByLabel("Gradient accumulation").focus(); await page.keyboard.press("ArrowRight"); // 2 → 3
  await page.getByLabel("Save a checkpoint every (steps)").fill("500");
  await page.getByRole("button", { name: /Train on “e2e-ds”/ }).click();
  await expect.poll(() => body).not.toBeNull();
  expect(body).toMatchObject({
    name: "e2e-ds", steps: 1500, lora_r: 32, lora_alpha: 68, lora_dropout: 0.05, lr: 1e-4, targets: "Attention + MLP (stronger)",
    batch_tokens: 4096, grad_acc: 3, warmup: 0.02, save_every: 500, resume: false, patience: 0,
  });
});

// ---------- Multi-voice ----------
test("multi-voice simultaneous: validation, then one take per voice, the mix and a zip", async ({ page, request }) => {
  await page.goto("/multi");
  await page.getByRole("checkbox", { name: "stub-ali" }).check();
  await page.getByRole("button", { name: /^Generate/ }).click();
  await expect(page.getByTestId("multi-problems")).toContainText("Pick at least 2 voices");
  await expect(page.getByTestId("multi-problems")).toContainText("Write the text");
  await page.getByRole("checkbox", { name: "stub-sara" }).check();
  await page.getByLabel("Text for every voice").fill("پہلا جملہ یہاں ہے۔");
  await page.getByRole("checkbox", { name: /Also make one track/ }).check();
  const req = page.waitForRequest(r => r.url().endsWith("/api/multi") && r.method() === "POST");
  await page.getByRole("button", { name: "Generate 2 voices" }).click();
  const body = (await req).postDataJSON();
  expect(body).toMatchObject({ mode: "simultaneous", voices: ["stub-ali", "stub-sara"], text: "پہلا جملہ یہاں ہے۔", mix: true, language: "Urdu" });
  expect(body).not.toHaveProperty("voice");
  expect(body).not.toHaveProperty("lines");
  await expect(page.getByTestId("take")).toHaveCount(2, { timeout: 30_000 });
  await expect(page.getByLabel("stub-ali audio")).toBeVisible();
  await expect(page.getByTestId("mix")).toBeVisible();
  const zip = await page.getByRole("link", { name: "Download all (zip)" }).getAttribute("href");
  const res = await request.get(zip!);
  expect(res.status()).toBe(200);
  expect((await res.body()).subarray(0, 2).toString()).toBe("PK");
  await expect(page.getByRole("alert").filter({ hasText: /\S/ })).toHaveCount(0);
});

test("multi-voice consecutive: paste script (with an unmatched name), reorder, generate a dialogue", async ({ page, request }) => {
  await page.goto("/multi");
  await page.getByRole("tab", { name: /Consecutive/ }).click();
  await expect(page.getByRole("tab", { name: /Consecutive/ })).toHaveAttribute("aria-selected", "true");
  // validation on the empty starter rows
  await page.getByRole("button", { name: "Generate dialogue" }).click();
  await expect(page.getByTestId("multi-problems")).toContainText("Line 1 is empty");

  await page.getByText("Paste script", { exact: true }).click();
  await page.getByLabel("Script to paste").fill("stub-ali: پہلا جملہ یہاں ہے۔\nBilal: kya haal hai\n\nSTUB-SARA: Hello, kaise hain?\njust words, no speaker");
  await page.getByRole("button", { name: "Use this script" }).click();
  const failed = page.getByTestId("parse-failed");
  await expect(failed).toContainText("2 lines couldn’t be matched");
  await expect(failed).toContainText("“Bilal” is not one of your voices");
  await expect(failed).toContainText("Line 5: no speaker name");
  await expect(page.getByTestId("script-row")).toHaveCount(2);
  await expect(page.getByLabel("Speaker for line 2")).toHaveValue("stub-sara");       // case-insensitive match keeps the real name
  // reorder, add, remove
  await page.getByRole("button", { name: "Move line 1 down" }).click();
  await expect(page.getByLabel("Speaker for line 1")).toHaveValue("stub-sara");
  await page.getByRole("button", { name: "Add line" }).click();
  await expect(page.getByTestId("script-row")).toHaveCount(3);
  await page.getByRole("button", { name: "Remove line 3" }).click();
  await expect(page.getByTestId("script-row")).toHaveCount(2);

  const req = page.waitForRequest(r => r.url().endsWith("/api/multi") && r.method() === "POST");
  await page.getByRole("button", { name: "Generate dialogue" }).click();
  const body = (await req).postDataJSON();
  expect(body).toMatchObject({ mode: "consecutive", gap: 0.4, lines: [{ voice: "stub-sara", text: "Hello, kaise hain?" }, { voice: "stub-ali", text: "پہلا جملہ یہاں ہے۔" }] });
  expect(body).not.toHaveProperty("voice");
  await expect(page.getByTestId("dialogue-line")).toHaveCount(2, { timeout: 30_000 });
  await expect(page.getByLabel("Whole dialogue")).toBeVisible();
  for (const k of ["WAV", "MP3", "SRT", "TXT"]) await expect(page.getByRole("link", { name: k, exact: true })).toBeVisible();
  const srt = await page.getByRole("link", { name: "SRT", exact: true }).getAttribute("href");
  expect((await request.get(srt!)).status()).toBe(200);
  await page.getByRole("button", { name: "Play line 1" }).click();
  await expect(page.getByLabel("Line 1 audio")).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: /\S/ }).filter({ hasNotText: /couldn’t be matched/ })).toHaveCount(0);   // only the paste report remains
});

test("a 422 from the API is shown as readable field messages, not raw JSON", async ({ page }) => {
  await page.route(`${API}/api/multi`, r => r.fulfill({ status: 422, headers: CORS, body: JSON.stringify({ detail: [{ type: "too_long", loc: ["body", "voices"], msg: "List should have at most 8 items after validation, not 9" }] }) }));
  await page.goto("/multi");
  await page.getByRole("checkbox", { name: "stub-ali" }).check();
  await page.getByRole("checkbox", { name: "stub-sara" }).check();
  await page.getByLabel("Text for every voice").fill("Hello");
  await page.getByRole("button", { name: "Generate 2 voices" }).click();
  const err = page.getByRole("alert").filter({ hasText: /voices: List should have at most 8 items/ });
  await expect(err).toBeVisible();
  await expect(err).not.toContainText("{");
});

test("multi-voice: switching tabs while a dialogue renders keeps the job, its result and the rows", async ({ page }) => {
  await page.goto("/multi");
  await page.getByRole("tab", { name: /Consecutive/ }).click();
  await page.getByLabel("Line 1 text").fill("پہلا جملہ یہاں ہے۔");
  await page.getByLabel("Line 2 text").fill("Hello, kaise hain?");
  await page.getByRole("button", { name: "Generate dialogue" }).click();
  await page.getByRole("tab", { name: /Simultaneous/ }).click();
  await expect(page.getByRole("tabpanel", { name: /Simultaneous/ })).toBeVisible();
  await page.waitForTimeout(500);
  await page.getByRole("tab", { name: /Consecutive/ }).click();
  await expect(page.getByLabel("Line 2 text")).toHaveValue("Hello, kaise hain?");
  await expect(page.getByTestId("dialogue-line")).toHaveCount(2, { timeout: 30_000 });
});

test("multi-voice: character limits show live counters and block Generate when over", async ({ page }) => {
  await page.route(`${API}/api/status`, async route => {
    const res = await route.fetch(); const body = await res.json();
    body.multi_limits = { ...(body.multi_limits ?? {}), sim_text_chars: 50, sim_total_chars: 60, line_chars: 30, dialogue_total_chars: 40 };
    await route.fulfill({ response: res, json: body });
  });
  await page.goto("/multi");
  await page.getByRole("checkbox", { name: "stub-ali" }).check();
  await page.getByRole("checkbox", { name: "stub-sara" }).check();
  const box = page.getByLabel("Text for every voice");
  await expect(box).toHaveAttribute("maxlength", "50");
  await box.fill("a".repeat(40));
  await expect(page.getByText("Characters: 40 / 50")).toBeVisible();
  await expect(page.getByTestId("multi-limits")).toContainText("2 voices × 40 characters = 80");
  await expect(page.getByRole("button", { name: "Generate 2 voices" })).toBeDisabled();
  await box.fill("a".repeat(20));
  await expect(page.getByTestId("multi-limits")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Generate 2 voices" })).toBeEnabled();
  await page.getByRole("tab", { name: /Consecutive/ }).click();
  await expect(page.getByLabel("Line 1 text")).toHaveAttribute("maxlength", "30");
  await page.getByLabel("Line 1 text").fill("b".repeat(25));
  await page.getByLabel("Line 2 text").fill("c".repeat(25));
  await expect(page.getByText("Dialogue characters: 50 / 40")).toBeVisible();
  await expect(page.getByRole("button", { name: "Generate dialogue" })).toBeDisabled();
});

test("401 from the API: pill says Key needed and the notice points to Settings → API key", async ({ page }) => {
  await page.route(`${API}/api/status`, r => r.fulfill({ status: 401, headers: CORS, body: JSON.stringify({ detail: "Missing or wrong API key" }) }));
  await page.goto("/");
  await expect(page.getByTestId("conn-pill")).toContainText("Key needed");
  const notice = page.getByRole("alert").filter({ hasText: /needs an API key/ });
  await expect(notice).toContainText("Missing or wrong API key");
  await notice.getByRole("link", { name: /Settings → API key/ }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByText("The API rejected the request — enter the key it was started with.")).toBeVisible();
});
