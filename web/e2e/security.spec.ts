import { expect, Page, Route, test } from "@playwright/test";
import { CONSENT, createVoice, wavBytes } from "./helpers";

// Security hardening: consent gate, legacy-voice badge, signed asset URLs (no key in any URL), Settings key hygiene,
// production security headers and a CSP that the built site never violates.
const API = "http://127.0.0.1:8000";
const CORS = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "GET, POST, OPTIONS", "content-type": "application/json" };
const json = (body: unknown, status = 200) => ({ status, headers: CORS, body: JSON.stringify(body) });
const PAGES = ["/", "/guide", "/voices", "/multi", "/captures", "/live", "/compare", "/train", "/history", "/assistant", "/settings"];
const KEY = "test-key-for-e2e";

test.beforeAll(async ({ browser }) => {
  const page = await browser.newPage(); await createVoice(page); await page.close();
});

/** Pretend the backend needs a key and can sign: seed a key, answer /api/health with auth_required, sign every path. */
async function signingBackend(page: Page, opts: { sign?: "ok" | "404" } = {}) {
  const calls: string[][] = [];
  await page.addInitScript(([k, api]) => localStorage.setItem("voice-cloner.apikeys", JSON.stringify({ [api]: k })), [KEY, API]);
  await page.route(`${API}/api/health`, r => r.fulfill(json({ ok: true, auth_required: true, version: "test" })));
  await page.route(`${API}/api/sign`, async (r: Route) => {
    if (r.request().method() === "OPTIONS") return r.fulfill({ status: 204, headers: CORS });
    if (opts.sign === "404") return r.fulfill(json({ detail: "Not Found" }, 404));
    expect(r.request().headers()["x-api-key"]).toBe(KEY);
    const { paths } = r.request().postDataJSON() as { paths: string[] };
    calls.push(paths);
    const exp = Math.floor(Date.now() / 1000) + 3600;
    return r.fulfill(json({ urls: Object.fromEntries(paths.map(p => [p, `${p}${p.includes("?") ? "&" : "?"}sig=testsig&exp=${exp}`])) }));
  });
  return calls;
}

/** Records the text fields of every FormData the page POSTs (Playwright can't read multipart bodies that carry files). */
const recordForms = (page: Page) => page.addInitScript(() => {
  const w = window as unknown as { __forms: { url: string; fields: Record<string, string> }[] }; w.__forms = [];
  const f = window.fetch.bind(window);
  window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.body instanceof FormData) w.__forms.push({ url: String(input), fields: Object.fromEntries([...init.body.entries()].filter((e): e is [string, string] => typeof e[1] === "string")) });
    return f(input, init);
  };
});
const formsTo = (page: Page, url: string) => page.evaluate(u => (window as unknown as { __forms: { url: string; fields: Record<string, string> }[] }).__forms.filter(x => x.url === u).map(x => x.fields), url);

/** Every URL the page exposes in src/href attributes. */
const domUrls = (page: Page) => page.evaluate(() => [...document.querySelectorAll("[src],[href]")].map(e => e.getAttribute("src") ?? e.getAttribute("href") ?? ""));

// ---------- Consent ----------
test("consent checkbox gates voice creation and the request carries consent=true", async ({ page }) => {
  await recordForms(page);
  await page.goto("/voices");
  await page.getByLabel("Name", { exact: true }).fill("zz-consent-e2e");
  await page.locator('input[type="file"]').first().setInputFiles({ name: "ref.wav", mimeType: "audio/wav", buffer: wavBytes() });
  const save = page.getByRole("button", { name: "Save voice" });
  await expect(save).toBeDisabled();
  await page.getByRole("checkbox", { name: CONSENT }).first().check();
  await expect(save).toBeEnabled();
  await save.click();
  await expect(page.getByText(/saved|✅/i).first()).toBeVisible();
  expect(await formsTo(page, `${API}/api/voices`)).toEqual([expect.objectContaining({ name: "zz-consent-e2e", consent: "true" })]);
});

test("importing a profile also needs consent", async ({ page }) => {
  await recordForms(page);
  await page.goto("/voices");
  await page.locator('input[type="file"][accept*="zip"]').setInputFiles({ name: "p.zip", mimeType: "application/zip", buffer: Buffer.from("PK\x03\x04") });
  const btn = page.getByRole("button", { name: "Import profile" });
  await expect(btn).toBeDisabled();
  await page.getByRole("checkbox", { name: CONSENT }).nth(1).check();
  await expect(btn).toBeEnabled();
  await btn.click();
  await expect.poll(() => formsTo(page, `${API}/api/voices/import`)).toEqual([expect.objectContaining({ consent: "true" })]);
});

test("legacy voices without consent on record get a badge with an explanation", async ({ page }) => {
  await page.route(`${API}/api/voices`, r => r.request().method() === "GET"
    ? r.fulfill(json({ voices: ["stub-ali", "stub-sara"], consent: { "stub-ali": true, "stub-sara": false } }))
    : r.fallback());
  await page.goto("/voices");
  const library = page.locator("li").filter({ has: page.getByRole("button", { name: /stub-/ }) });
  await expect(library.filter({ hasText: "stub-sara" }).getByTestId("no-consent")).toBeVisible();
  await expect(library.filter({ hasText: "stub-sara" }).getByTestId("no-consent")).toHaveAttribute("title", /before the studio asked for consent/);
  await expect(library.filter({ hasText: "stub-ali" }).getByTestId("no-consent")).toHaveCount(0);
});

test("AI-disclosure notice sits next to the export options", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Script", { exact: true }).fill("پہلا جملہ یہاں ہے۔");
  await page.getByRole("button", { name: "Render", exact: true }).click();
  await expect(page.getByTestId("waveform")).toBeVisible();
  await expect(page.getByTestId("ai-notice").first()).toContainText("AI-generated");
  await page.getByRole("button", { name: /Export options/ }).click();
  await expect(page.getByRole("dialog", { name: /Export options for/ }).getByTestId("ai-notice")).toBeVisible();
});

// ---------- Signed URLs ----------
test("with a key, audio and downloads use signed URLs from /api/sign — never the key", async ({ page, request }) => {
  const calls = await signingBackend(page);
  await page.goto("/voices");
  await page.getByRole("button", { name: "stub-ali" }).click();
  const audio = page.locator("audio").first();
  await expect(audio).toHaveAttribute("src", /\/api\/voices\/stub-ali\/audio\?.*sig=testsig/);
  const src = (await audio.getAttribute("src"))!;
  expect(src).not.toMatch(/[?&]key=/);
  expect(src.startsWith(`${API}/api/voices/stub-ali/audio?session=`)).toBe(true);
  expect((await request.get(src)).status()).toBe(200);                                   // the backend still serves it
  const exp = await page.getByRole("link", { name: /Export profile/ }).getAttribute("href");
  expect(exp).toMatch(/sig=testsig/);
  expect(calls.flat().length).toBeGreaterThan(0);
  expect(calls.flat().every(p => p.startsWith("/api/"))).toBe(true);
  expect(calls.every(c => c.length <= 200)).toBe(true);
});

test("an older backend without /api/sign falls back to the old ?key= URL", async ({ page }) => {
  await signingBackend(page, { sign: "404" });
  await page.goto("/voices");
  await page.getByRole("button", { name: "stub-ali" }).click();
  await expect(page.locator("audio").first()).toHaveAttribute("src", new RegExp(`/api/voices/stub-ali/audio\\?.*key=${KEY}`));
});

test("no key= anywhere in the DOM, and job event streams are signed too", async ({ page }) => {
  await signingBackend(page);
  const streams: string[] = [];
  page.on("request", r => { if (r.url().includes("/events")) streams.push(r.url()); });
  await page.goto("/");
  await page.getByLabel("Script", { exact: true }).fill("پہلا جملہ یہاں ہے۔");
  await page.getByRole("button", { name: "Render", exact: true }).click();
  await expect(page.getByTestId("waveform")).toBeVisible();
  await page.getByRole("button", { name: /Export options/ }).click();
  await expect(page.getByRole("link", { name: /Download bundle/ })).toHaveAttribute("href", /sig=testsig/);
  const urls = [...await domUrls(page)];
  for (const p of ["/history", "/voices", "/multi"]) { await page.goto(p); await page.waitForLoadState("load"); urls.push(...await domUrls(page)); }
  expect(urls.filter(u => /[?&]key=/.test(u))).toEqual([]);
  expect(streams.length).toBeGreaterThan(0);
  expect(streams.every(u => u.includes("sig=testsig") && !/[?&]key=/.test(u))).toBe(true);
});

test("without a key (key-less local backend) URLs stay plain: no signing round trip", async ({ page }) => {
  let signed = 0;
  await page.route(`${API}/api/sign`, r => { signed++; return r.fallback(); });
  await page.goto("/voices");
  await page.getByRole("button", { name: "stub-ali" }).click();
  await expect(page.locator("audio").first()).toHaveAttribute("src", /\/api\/voices\/stub-ali\/audio\?session=/);
  const src = await page.locator("audio").first().getAttribute("src");
  expect(src).not.toMatch(/sig=|key=/);
  expect(signed).toBe(0);
});

// ---------- Settings key hygiene ----------
test("Settings masks the key with show/hide and can forget the backend", async ({ page }) => {
  await page.addInitScript(() => { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("voice-cloner.apikeys", JSON.stringify({ "http://127.0.0.1:8000": "hunter2-key" })); localStorage.setItem("voice-cloner.api", "http://127.0.0.1:8000"); sessionStorage.setItem("seeded", "1"); } });
  await page.goto("/settings");
  const field = page.getByLabel("API key");
  await expect(field).toHaveAttribute("type", "password");
  await expect(field).toHaveValue("hunter2-key");
  await page.getByRole("button", { name: "Show the key" }).click();
  await expect(field).toHaveAttribute("type", "text");
  await page.getByRole("button", { name: "Hide the key" }).click();
  await expect(field).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Forget this backend" }).click();
  await Promise.all([page.waitForEvent("load"), page.getByRole("button", { name: "Yes, forget it" }).click()]);
  expect(await page.evaluate(() => [localStorage.getItem("voice-cloner.api"), localStorage.getItem("voice-cloner.apikeys"), localStorage.getItem("voice-cloner.apikey")])).toEqual([null, null, null]);
  await expect(page.getByLabel("API key")).toHaveValue("");
});

test("the connect-fragment boot script is the first inline script, ahead of the font stylesheet", async ({ page }) => {
  await page.goto("/");
  const order = await page.evaluate(() => [...document.head.children].map(e => e.tagName === "SCRIPT" ? (e.textContent?.includes("__vcConnect") ? "boot" : (e as HTMLScriptElement).src ? "src" : "inline") : e.getAttribute("href")?.includes("fonts.googleapis.com/css") ? "font" : "other"));
  const boot = order.indexOf("boot");
  expect(boot).toBeGreaterThanOrEqual(0);
  expect(boot).toBeLessThan(order.indexOf("font"));
  expect(order.slice(0, boot)).not.toContain("inline");                                  // the first inline script: runs during parsing, before the app's (async) scripts start any request
});

test("429 lockout shows the wait-5-minutes notice", async ({ page }) => {
  await page.route(`${API}/api/status`, r => r.fulfill(json({ detail: "Too many wrong keys — wait 5 minutes" }, 429)));
  await page.goto("/");
  await expect(page.getByRole("alert").filter({ hasText: /Too many wrong keys — wait 5 minutes/ }).first()).toBeVisible();
});

// ---------- Connect links: confirm, per-origin keys, pairing ----------
const EVIL = "https://evil.example";
/** A saved backend with its own key, and a listener that records every request to EVIL (answered, so nothing hangs). */
async function savedBackend(page: Page) {
  await page.addInitScript(([api]) => {
    if (sessionStorage.getItem("seeded")) return;
    localStorage.setItem("voice-cloner.api", api); localStorage.setItem("voice-cloner.apikeys", JSON.stringify({ [api]: "good-key" }));
    sessionStorage.setItem("seeded", "1");
  }, [API]);
  const evil: { url: string; key?: string }[] = [];
  await page.route(`${EVIL}/**`, r => { evil.push({ url: r.request().url(), key: r.request().headers()["x-api-key"] }); return r.fulfill(json({ detail: "nope" }, 503)); });
  return evil;
}

test("a connect link to another address shows a confirm dialog and sends nothing there before Connect — and never the old key", async ({ page }) => {
  const evil = await savedBackend(page);
  await page.goto(`/#api=${encodeURIComponent(EVIL)}`);
  const dlg = page.getByRole("alertdialog", { name: "Connect to a backend?" });
  await expect(dlg).toContainText(EVIL);
  await expect(dlg).toContainText("Never use a link someone else sent you.");
  await expect(page.getByRole("button", { name: "Cancel" })).toBeFocused();
  await expect(page.getByTestId("conn-pill")).toContainText(/^Connected/);          // the old backend is still in use meanwhile
  await page.waitForTimeout(1000);
  expect(evil).toEqual([]);
  expect(await page.evaluate(() => localStorage.getItem("voice-cloner.api"))).toBe(API);
  await Promise.all([page.waitForEvent("load"), dlg.getByRole("button", { name: "Connect", exact: true }).click()]);
  await expect.poll(() => evil.length).toBeGreaterThan(0);                              // now it talks to the new address…
  await page.waitForTimeout(500);
  expect(evil.filter(r => r.key)).toEqual([]);                                          // …but never with the old key
  expect(evil.filter(r => r.url.includes("/api/sign"))).toEqual([]);
  expect(await page.evaluate(() => [localStorage.getItem("voice-cloner.api"), localStorage.getItem("voice-cloner.apikeys")]))
    .toEqual([EVIL, JSON.stringify({ [API]: "good-key" })]);                               // no key paired with the new base
});

test("Cancel keeps the current backend and key", async ({ page }) => {
  const evil = await savedBackend(page);
  await page.goto(`/settings#api=${encodeURIComponent(EVIL)}&key=stolen`);
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByTestId("connect-dialog")).toHaveCount(0);
  expect(new URL(page.url()).hash).toBe("");
  expect(await page.evaluate(() => [localStorage.getItem("voice-cloner.api"), localStorage.getItem("voice-cloner.apikeys")]))
    .toEqual([API, JSON.stringify({ [API]: "good-key" })]);
  await expect(page.getByLabel("API key")).toHaveValue("good-key");
  expect(evil).toEqual([]);
});

test("keys are stored per backend origin; the old single key migrates once to the saved address", async ({ page }) => {
  const seen: (string | undefined)[] = [];
  page.on("request", r => { if (r.url().startsWith(`${API}/api/status`)) seen.push(r.headers()["x-api-key"]); });
  await page.addInitScript(([api]) => { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("voice-cloner.api", api); localStorage.setItem("voice-cloner.apikey", "old-key"); sessionStorage.setItem("seeded", "1"); } }, [API]);
  await page.goto("/settings");
  await expect.poll(() => seen.includes("old-key")).toBe(true);
  expect(await page.evaluate(() => [localStorage.getItem("voice-cloner.apikey"), localStorage.getItem("voice-cloner.apikeys")])).toEqual([null, JSON.stringify({ [API]: "old-key" })]);
  // Pointing Settings at another address does not take the key along; switching back finds it again.
  await page.getByLabel("Backend address").fill("http://127.0.0.1:8001");
  await Promise.all([page.waitForEvent("load"), page.getByRole("button", { name: "Save address" }).click()]);
  await expect(page.getByLabel("API key")).toHaveValue("");
  await page.getByLabel("Backend address").fill(API);
  await Promise.all([page.waitForEvent("load"), page.getByRole("button", { name: "Save address" }).click()]);
  await expect(page.getByLabel("API key")).toHaveValue("old-key");
});

/** /api/pair mock: "good" trades for a key once; anything else is used/expired. */
async function pairing(page: Page) {
  const calls: { body: unknown; key?: string }[] = [];
  await page.route(`${API}/api/pair`, r => {
    if (r.request().method() === "OPTIONS") return r.fulfill({ status: 204, headers: CORS });
    const body = r.request().postDataJSON() as { code: string };
    calls.push({ body, key: r.request().headers()["x-api-key"] });
    return r.fulfill(body.code === "good" ? json({ key: "paired-key" }) : json({ detail: "Pairing code already used or expired" }, 410));
  });
  return calls;
}

test("pairing link: after Connect the one-time code is traded for the key (sent without any key)", async ({ page }) => {
  const calls = await pairing(page);
  await page.goto(`/#api=${encodeURIComponent(API)}&pair=good`);
  await expect(page.getByTestId("connect-dialog")).toBeVisible();
  expect(calls).toEqual([]);
  await Promise.all([page.waitForEvent("load"), page.getByRole("button", { name: "Connect", exact: true }).click()]);
  expect(calls).toEqual([{ body: { code: "good" }, key: undefined }]);
  expect(await page.evaluate(() => [localStorage.getItem("voice-cloner.api"), localStorage.getItem("voice-cloner.apikeys")]))
    .toEqual([API, JSON.stringify({ [API]: "paired-key" })]);
});

test("a used or expired pairing code explains what to do", async ({ page }) => {
  await pairing(page);
  await page.goto(`/#api=${encodeURIComponent(API)}&pair=used`);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByTestId("connect-dialog").getByRole("alert")).toHaveText("This connect link has already been used or expired — start the backend again or paste the key in Settings.");
  await expect(page.getByTestId("connect-dialog").getByRole("link", { name: "Open Settings" })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("voice-cloner.apikeys"))).toBeNull();
});

test("Settings → Pair another device shows a one-time connect link with a copy button", async ({ page }) => {
  let key: string | undefined;
  await page.addInitScript(([api]) => localStorage.setItem("voice-cloner.apikeys", JSON.stringify({ [api]: "my-key" })), [API]);
  await page.route(`${API}/api/pair/new`, r => {
    if (r.request().method() === "OPTIONS") return r.fulfill({ status: 204, headers: CORS });
    key = r.request().headers()["x-api-key"];
    return r.fulfill(json({ code: "abc123", expires_in: 600 }));
  });
  await page.goto("/settings");
  const card = page.getByTestId("pair-device");
  await card.getByRole("button", { name: "Make a pairing link" }).click();
  await expect(card.getByTestId("pair-link")).toHaveText(`http://127.0.0.1:3000/#api=${encodeURIComponent(API)}&pair=abc123`);
  await expect(card.getByRole("button", { name: "Copy link" })).toBeVisible();
  await expect(card).toContainText("Works once, within 10 minutes.");
  expect(key).toBe("my-key");
});

// ---------- Headers + CSP (production build) ----------
test("the Next server sends the security headers", async ({ page }) => {
  const res = await page.request.get("/");
  const h = res.headers();
  expect(h["strict-transport-security"]).toBe("max-age=63072000; includeSubDomains");
  expect(h["x-content-type-options"]).toBe("nosniff");
  expect(h["referrer-policy"]).toBe("no-referrer");
  expect(h["x-frame-options"]).toBe("DENY");
  expect(h["permissions-policy"]).toBe("microphone=(self), camera=(), geolocation=()");
  const csp = h["content-security-policy"];
  for (const d of ["default-src 'self'", "frame-ancestors 'none'", "base-uri 'self'", "form-action 'self'", "object-src 'none'",
    "connect-src 'self' http: https: ws: wss:", "media-src 'self' blob: http: https:", "font-src 'self' https://fonts.gstatic.com",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com", "img-src 'self' data: blob:"]) expect(csp).toContain(d);
  expect(csp).toMatch(/script-src 'self' 'nonce-[A-Za-z0-9+/=]+' 'strict-dynamic'/);
  expect(csp).not.toContain("unsafe-eval");
  // a fresh nonce per response
  expect((await page.request.get("/")).headers()["content-security-policy"]).not.toBe(csp);
});

test("production build: no Content-Security-Policy violations on any page, in either language", async ({ page }) => {
  const violations: string[] = [];
  page.on("console", m => { if (/Content.Security.Policy/i.test(m.text())) violations.push(`${page.url()}: ${m.text()}`); });
  await page.addInitScript(() => document.addEventListener("securitypolicyviolation", e => {
    const w = window as unknown as { __csp?: string[] }; (w.__csp ??= []).push(`${e.violatedDirective} ${e.blockedURI}`);
  }));
  for (const lang of ["en", "ur"]) for (const path of PAGES) {
    const res = await page.goto(`${path}?lang=${lang}`);
    expect(res?.headers()["content-security-policy"]).toContain("'nonce-");
    await expect(page.getByTestId("conn-pill")).toContainText(lang === "ur" ? /کنکٹڈ/ : /Connected/);  // the app hydrated: its scripts ran
    violations.push(...(await page.evaluate(() => (window as unknown as { __csp?: string[] }).__csp ?? [])).map(v => `${path}?lang=${lang}: ${v}`));
  }
  expect(violations).toEqual([]);
});
