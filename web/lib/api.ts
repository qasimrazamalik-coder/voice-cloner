const API_KEY_URL = "voice-cloner.api";
const DEFAULT_API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const cleanBase = (v: string) => { try { const u = new URL(v.trim()); return /^https?:$/.test(u.protocol) ? u.origin : ""; } catch { return ""; } };
/** Where the backend is: an address saved in this browser (Settings, or a connect link) wins over the build-time default. */
export const apiBase = (): string => {
  if (typeof window === "undefined") return DEFAULT_API;
  try { return cleanBase(localStorage.getItem(API_KEY_URL) ?? "") || DEFAULT_API; } catch { return DEFAULT_API; }
};
export const setApiBase = (v: string) => { try { const c = cleanBase(v); c ? localStorage.setItem(API_KEY_URL, c) : localStorage.removeItem(API_KEY_URL); } catch { /* private mode */ } };

// ---- API keys, one per backend origin ----
// localStorage "voice-cloner.apikeys" = {origin: key}. A key is only ever sent to the origin it was saved or paired with, so a
// link that re-points the studio can never carry an existing key to another address.
const KEYS_KEY = "voice-cloner.apikeys", OLD_KEY = "voice-cloner.apikey";
function readKeys(): Record<string, string> {
  try { const v = JSON.parse(localStorage.getItem(KEYS_KEY) ?? "{}"); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch { return {}; }
}
function writeKeys(m: Record<string, string>) {
  try { Object.keys(m).length ? localStorage.setItem(KEYS_KEY, JSON.stringify(m)) : localStorage.removeItem(KEYS_KEY); } catch { /* private mode */ }
}
/** The key saved for `base` (default: the current backend), or "". */
export const getApiKey = (base = apiBase()): string => {
  if (typeof window === "undefined") return "";
  const b = cleanBase(base); const k = b ? readKeys()[b] : undefined;
  return typeof k === "string" ? k : "";
};
/** Saves (or, if empty, removes) the key for `base` (default: the current backend). */
export const setApiKey = (k: string, base = apiBase()) => {
  const b = cleanBase(base); if (!b || typeof window === "undefined") return;
  const m = readKeys(), v = k.trim();
  if (v) m[b] = v; else delete m[b];
  writeKeys(m);
};
/** One-time move of the old single "voice-cloner.apikey" to the address it was being used with. */
function migrateKey() {
  if (typeof window === "undefined") return;
  try {
    const old = localStorage.getItem(OLD_KEY);
    if (old === null) return;
    if (old.trim() && !getApiKey()) setApiKey(old);
    localStorage.removeItem(OLD_KEY);
  } catch { /* private mode */ }
}

/** Clears the saved backend address and its key from this browser ("Forget this backend" in Settings). */
export function forgetBackend() {
  setApiKey("", apiBase());
  try { localStorage.removeItem(API_KEY_URL); localStorage.removeItem(OLD_KEY); } catch { /* private mode */ }
  signCache.clear(); authInfo.clear(); legacyBases.clear();
}

// ---- Connect links ----
/** A connect link waiting for the user: `#api=<base>&pair=<one-time code>` (or `&key=` from older backends). */
export type PendingConnect = { api: string; key?: string; pair?: string; /** same address as now: no confirmation needed */ same?: boolean };
let pending: PendingConnect | null = null;
export const pendingConnect = () => pending;
export const cancelConnect = () => { pending = null; };

/** `/#api=…&pair=…` (printed by `python -m voice_cloner api` / `up`) is read once and the fragment removed. The inline boot script
 *  (CONNECT_BOOT) already moved it into memory and wiped it from the address bar before anything loaded; this reads that copy.
 *  Nothing is saved and nothing is sent to a new address here: a link that changes the backend waits for the confirm dialog. */
function connectFromHash() {
  if (typeof window === "undefined") return;
  const w = window as unknown as { __vcConnect?: string };
  const raw = w.__vcConnect ?? (window.location.hash.includes("api=") ? window.location.hash.slice(1) : "");
  delete w.__vcConnect;
  if (!raw) return;
  if (window.location.hash) history.replaceState(history.state, "", window.location.pathname + window.location.search);
  const q = new URLSearchParams(raw);
  const api = cleanBase(q.get("api") ?? "");
  if (!api) return;
  const key = q.get("key")?.trim() || undefined, pair = q.get("pair")?.trim() || undefined;
  if (hasSavedApi() && apiBase() === api) {
    if (key) setApiKey(key, api);
    if (pair) pending = { api, pair, same: true };
    return;
  }
  pending = { api, key, pair };
}

/** The pairing code was already used or has expired (401/410 from /api/pair). */
export class PairUsedError extends Error { constructor() { super("pair code used or expired"); this.name = "PairUsedError"; } }

/** The user said yes: switch to the link's backend, then store its key (from the link, or by trading the one-time code via
 *  POST /api/pair — sent without any key). The new address is saved even if pairing fails, so the key can be pasted in Settings. */
export async function confirmConnect(): Promise<void> {
  const p = pending; pending = null;
  if (!p) return;
  setApiBase(p.api);
  signCache.clear(); authInfo.clear(); legacyBases.clear();
  if (p.key) setApiKey(p.key, p.api);
  if (p.pair) {
    const r = await fetch(p.api + "/api/pair", { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: p.pair }) });
    if (r.status === 401 || r.status === 410) throw new PairUsedError();
    if (r.status === 409) return;                 // the backend runs without a key: nothing to pair, already connected
    const j = await parse<{ key?: string }>(r);
    if (!j.key) throw new ApiError(r.status, "The backend sent no key.");
    setApiKey(j.key, p.api);
  }
}

/** A one-time connect link for another device (Settings → Pair another device). */
export async function pairLink(): Promise<string> {
  const base = apiBase();
  const { code } = await send<{ code: string }>("/api/pair/new");
  return `${window.location.origin}/#${new URLSearchParams({ api: base, pair: code })}`;
}

export type ModelInfo = { label: string; id: string; langs: string[] };
export type Status = {
  version: string; gpu: string; languages: string[]; models: ModelInfo[]; auto: string;
  adapters: string[]; voices: string[]; datasets: string[]; quality: string[];
  styles: Record<string, { speed: number; pause: number }>;
  train_presets: Record<string, unknown>; base_adapter: string; busy: boolean;
  /** Fine-grained cloning controls (newer backends only). A null default means "follow the quality preset". */
  advanced?: Record<string, AdvancedSpec>;
  /** Multi-voice size limits (newer backends); see MULTI_LIMITS for the fallback. */
  multi_limits?: Partial<MultiLimits>;
};
export type MultiLimits = { max_voices: number; sim_text_chars: number; sim_total_chars: number; max_lines: number; line_chars: number; dialogue_total_chars: number };
export const MULTI_LIMITS: MultiLimits = { max_voices: 8, sim_text_chars: 5000, sim_total_chars: 40000, max_lines: 200, line_chars: 2000, dialogue_total_chars: 20000 };
export type AdvancedSpec = {
  min?: number; max?: number; default: number | boolean | null; type?: "bool" | "int" | "float" | string; label: string; help: string; step?: number;
  /** What "Auto" resolves to for each quality preset label, when the backend says. */
  by_quality?: Record<string, number>;
};
export type AdvancedValues = Record<string, number | boolean>;

// ---- Multi-voice ----
export type MultiFiles = { wav: string; mp3?: string };
export type MultiTake = { voice: string; files: MultiFiles; sim: number | null; err: number | null; badge: string; duration: number | null };
export type MultiLine = { index: number; voice: string; text: string; sim: number | null; err: number | null; badge: string; start: number; end: number; file: string };
export type MultiSimResult = { mode: "simultaneous"; stamp: string; takes: MultiTake[]; mix: MultiFiles | null; zip: string };
export type MultiSeqResult = { mode: "consecutive"; stamp: string; lines: MultiLine[]; files: { wav: string; mp3?: string; srt?: string; txt?: string }; zip: string };
export type MultiResult = MultiSimResult | MultiSeqResult;
export type Health = { ok: boolean; auth_required: boolean; version: string };
export type Part = {
  index: number; start: number | null; end: number | null; text: string; spoken: string; sim: number | null; err: number | null;
  badge: string; model: string; heard: string | null;
};
export type RenderResult = { stamp: string; parts: Part[]; files: Record<string, string> };
export type Clip = { id: string; sec: number; text: string };
export type HistoryItem = {
  stamp: string; title: string; language: string | null; duration: number | null; voice: string | null;
  adapter: string | null; models: string[]; sentences: string[]; files: Record<string, string>;
};

export type JobEvent =
  | { type: "progress"; frac: number; desc: string }
  | { type: "log"; text: string }
  | { type: "markdown"; text: string }
  | { type: "heard"; text: string }
  | { type: "audio"; sr: number; pcm: string }
  | { type: "train"; status: string; log: string; points: number[][] }
  | { type: "done"; result?: unknown }
  | { type: "error"; message: string };

const SESSION_KEY = "voice-cloner.session";
const store = {
  get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string) => { try { v ? localStorage.setItem(k, v) : localStorage.removeItem(k); } catch { /* private mode */ } },
};

/** One id per browser, so each tab of the studio keeps its own render session on the API. */
export function sessionId(): string {
  if (typeof window === "undefined") return "";
  let id = store.get(SESSION_KEY);
  if (!id) { id = (crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`).replace(/[^\w-]/g, "").slice(0, 60); store.set(SESSION_KEY, id); }
  return id;
}

/** Request headers for `base`: the key goes only with the backend it belongs to. */
const headers = (base: string, extra: Record<string, string> = {}): Record<string, string> => {
  const h: Record<string, string> = { ...extra, "X-Session": sessionId() };
  const k = getApiKey(base); if (k) h["X-API-Key"] = k;
  return h;
};

// ---- Signed asset URLs ----
// <audio>, <a download> and EventSource can't send the X-API-Key header. Instead of putting the key in the URL (it would end up in
// browser history, server logs and copied links), the backend hands out short-lived signed URLs: POST /api/sign {paths} →
// {urls: {path: "path?sig=…&exp=…"}}. Requests are batched (one POST per tick, ≤200 paths) and cached until ~5 minutes before expiry.
// No key saved / backend says auth_required:false → plain URLs. Older backend without /api/sign (404) → the old ?key= URL.
type SignedUrl = { url: string; exp: number | null };
const REFRESH_MARGIN = 5 * 60_000, SIGN_BATCH = 200;
const signCache = new Map<string, { url: string; exp: number }>();
const authInfo = new Map<string, Promise<boolean>>();
const legacyBases = new Set<string>();
let queue: { path: string; base: string; key: string; resolve: (v: SignedUrl) => void }[] = [];
let flushTimer: ReturnType<typeof setTimeout> | null = null;

const withSession = (path: string) => `${path}${path.includes("?") ? "&" : "?"}${new URLSearchParams({ session: sessionId() })}`;
const plainUrl = (base: string, path: string): SignedUrl => ({ url: base + withSession(path), exp: null });
/** Pre-/api/sign backends only: the key rides in the query. Never used when the backend can sign. */
const legacyUrl = (base: string, path: string, key: string): SignedUrl => ({ url: `${base}${withSession(path)}&${new URLSearchParams({ key })}`, exp: null });
const cacheKey = (base: string, key: string, path: string) => `${base}\n${key}\n${path}`;

function authRequired(base: string): Promise<boolean> {
  let p = authInfo.get(base);
  if (!p) {
    p = fetch(base + "/api/health", { cache: "no-store" }).then(r => r.json()).then((h: Partial<Health>) => h.auth_required !== false).catch(() => true);
    authInfo.set(base, p);
    void p.then(v => { if (!v) setTimeout(() => authInfo.delete(base), 60_000); }); // re-check now and then in case the backend restarts with a key
  }
  return p;
}

function expiryOf(url: string): number {
  const e = Number(new URL(url, "http://x").searchParams.get("exp"));
  return Number.isFinite(e) && e > 0 ? e * 1000 : Date.now() + 55 * 60_000;
}

async function flush() {
  flushTimer = null;
  const items = queue; queue = [];
  const groups = new Map<string, typeof items>();
  for (const it of items) { const g = `${it.base}\n${it.key}`; groups.set(g, [...(groups.get(g) ?? []), it]); }
  for (const group of groups.values()) {
    const { base, key } = group[0];
    for (let i = 0; i < group.length; i += SIGN_BATCH) {
      const chunk = group.slice(i, i + SIGN_BATCH);
      const paths = [...new Set(chunk.map(c => c.path))];
      const ask = async (ps: string[]): Promise<Record<string, string>> => {
        try {
          const r = await fetch(base + "/api/sign", { method: "POST", headers: headers(base, { "Content-Type": "application/json" }), body: JSON.stringify({ paths: ps }) });
          if (r.status === 404) legacyBases.add(base);
          else if (r.ok) return ((await r.json()) as { urls?: Record<string, string> }).urls ?? {};
          // One path the backend won't sign (400) fails the whole batch: sign the rest one by one.
          else if (r.status === 400 && ps.length > 1) return Object.assign({}, ...(await Promise.all(ps.map(p => ask([p])))));
        } catch { /* unreachable: fall through to plain URLs, which fail the same way */ }
        return {};
      };
      const urls = await ask(paths);
      for (const c of chunk) {
        if (legacyBases.has(base)) { c.resolve({ url: `${base}${c.path}&${new URLSearchParams({ key })}`, exp: null }); continue; }
        const u = urls[c.path];
        if (!u) { c.resolve({ url: base + c.path, exp: null }); continue; }   // 401/429/other error: the plain URL fails visibly; nothing cached
        const full = /^https?:/.test(u) ? u : base + u, exp = expiryOf(full);
        signCache.set(cacheKey(base, key, c.path), { url: full, exp });
        c.resolve({ url: full, exp });
      }
    }
  }
}

/** The URL to put in src/href right now if one is ready without a network round trip (no key, or a fresh signed copy); else undefined. */
export function peekAsset(path: string): string | undefined {
  if (typeof window === "undefined") return undefined;
  const base = apiBase(), key = getApiKey(base), full = withSession(path);
  if (!key) return base + full;
  if (legacyBases.has(base)) return legacyUrl(base, path, key).url;
  const hit = signCache.get(cacheKey(base, key, full));
  return hit && hit.exp - Date.now() > REFRESH_MARGIN ? hit.url : undefined;
}

/** A URL the browser can load by itself (audio tags, downloads, EventSource): signed when the backend needs a key, plain otherwise. */
export async function signAsset(path: string): Promise<SignedUrl> {
  const base = apiBase(), key = getApiKey(base), full = withSession(path);
  if (!key) return plainUrl(base, path);
  if (legacyBases.has(base)) return legacyUrl(base, path, key);
  const hit = signCache.get(cacheKey(base, key, full));
  if (hit && hit.exp - Date.now() > REFRESH_MARGIN) return hit;
  if (!(await authRequired(base))) return plainUrl(base, path);
  return new Promise(resolve => {
    queue.push({ path: full, base, key, resolve });
    flushTimer ??= setTimeout(() => void flush(), 0);
  });
}


/** FastAPI error body → readable text. A 422 carries a list of {loc, msg}; show "field: problem" per item instead of raw JSON. */
export function detailMessage(j: { detail?: unknown }): string {
  const d = j?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map(e => {
    const it = e as { loc?: (string | number)[]; msg?: string };
    const where = (it.loc ?? []).filter(x => x !== "body").join(" › ");
    return `${where ? `${where}: ` : ""}${(it.msg ?? JSON.stringify(e)).replace(/^Value error, /, "")}`;
  }).join("; ");
  return JSON.stringify(d ?? j);
}

/** An HTTP error from the API: `status` is the code (401 = API key missing or wrong), `message` the server's readable reason. */
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); this.name = "ApiError"; }
}

async function parse<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { msg = detailMessage(await r.json()); } catch { /* keep status text */ }
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}

export const get = <T,>(path: string) => { const b = apiBase(); return fetch(b + path, { cache: "no-store", headers: headers(b) }).then(r => parse<T>(r)); };
export const send = <T,>(path: string, body?: unknown, method = "POST") =>
  { const b = apiBase(); return fetch(b + path, { method, headers: headers(b, { "Content-Type": "application/json" }), body: body === undefined ? undefined : JSON.stringify(body) }).then(r => parse<T>(r)); };
export const upload = <T,>(path: string, form: FormData) => { const b = apiBase(); return fetch(b + path, { method: "POST", headers: headers(b), body: form }).then(r => parse<T>(r)); };
export const cancelJob = (jobId: string) => send<{ status: string }>(`/api/jobs/${jobId}/cancel`);

/** Subscribe to a job's Server-Sent Events. Returns a function that stops listening. */
export function listen(jobId: string, onEvent: (e: JobEvent) => void): () => void {
  let es: EventSource | null = null, finished = false;
  void signAsset(`/api/jobs/${jobId}/events`).then(({ url }) => {
    if (finished) return;
    es = new EventSource(url);
    es.onmessage = m => {
      const e = JSON.parse(m.data) as JobEvent;
      onEvent(e);
      if (e.type === "done" || e.type === "error") { finished = true; es?.close(); }
    };
    es.onerror = () => {
      if (finished) return;
      es?.close();
      onEvent({ type: "error", message: "Lost connection to the API. Is `python -m voice_cloner api` still running?" });
    };
  });
  return () => { finished = true; es?.close(); };
}

export type ClipFlags = { total: number; flagged: number; clips: { id: string; dur: number; text: string; flags: string[]; reasons: string[] }[] };
export type Estimate = { data_minutes: number; clips: number; warnings: string[]; sec_per_step: number | null; eta_minutes: number | null; eta_note: string };
export type AdapterInfo = { name: string; base_model: string; exported: string | null; size_mb: number; training: Record<string, unknown> | null };

export const REPO_URL = "https://github.com/qasimrazamalik-coder/voice-cloner";
export const COLAB_URL = "https://colab.research.google.com/github/qasimrazamalik-coder/voice-cloner/blob/main/notebooks/Voice_Cloner_Colab.ipynb";
/** True once this browser has a backend address saved (Settings or a connect link). */
export const hasSavedApi = (): boolean => { try { return !!localStorage.getItem(API_KEY_URL); } catch { return false; } };
export const DOCS_URL ="https://github.com/qasimrazamalik-coder/voice-cloner/tree/main/docs";

/** POST a JSON body and read a Server-Sent Events reply (fetch, not EventSource, because EventSource can't POST). Each `data:` line is parsed as JSON. */
export async function streamSSE<E>(path: string, body: unknown, onEvent: (e: E) => void, signal?: AbortSignal): Promise<void> {
  const b = apiBase();
  const r = await fetch(b + path, { method: "POST", signal, headers: headers(b, { "Content-Type": "application/json", Accept: "text/event-stream" }), body: JSON.stringify(body) });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { msg = detailMessage(await r.json()); } catch { /* keep status text */ }
    throw new ApiError(r.status, msg);
  }
  if (!r.body) throw new Error("The API sent no stream.");
  const reader = r.body.getReader(), dec = new TextDecoder();
  let buf = "";
  const flush = (block: string) => {
    const data = block.split("\n").filter(l => l.startsWith("data:")).map(l => l.slice(5).replace(/^ /, "")).join("\n");
    if (!data) return;
    try { onEvent(JSON.parse(data) as E); } catch { /* ignore a malformed line */ }
  };
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) { flush(buf.slice(0, i)); buf = buf.slice(i + 2); }
  }
  if (buf.trim()) flush(buf);
}

// ---- Assistant ----
export type AssistantStatus = {
  backend: "ollama" | "openai" | "extractive"; model: string | null; url: string | null; reachable: boolean;
  docs: number; chunks: number; embeddings: boolean; hint: string | null;
};
export type Source = { id: string; title: string; source: string; heading: string; text: string; score: number };
export type ChatEvent =
  | { type: "sources"; sources: Source[] }
  | { type: "token"; text: string }
  | { type: "done"; mode: "llm" | "extractive"; model?: string | null }
  | { type: "error"; message: string };

// ---- Captures and transcription ----
export type CaptureSource = "upload" | "mic" | "dictation";
export type Capture = { id: string; created: number | string; duration: number; text: string; language: string; source: CaptureSource; title: string; favorite: boolean };
export type TranscribeResult = { id?: string; text: string; segments: { start: number; end: number; text: string }[]; language: string; duration: number };
export type TranscribeLanguage = "Auto" | "Urdu" | "English";

// ---- Export and effects ----
export type ExportFormat = { id: string; label: string; ext: string; mime: string; lossy: boolean };
export type EffectParam = { min: number; max: number; default: number; label: string };
export type EffectSchema = Record<string, Record<string, EffectParam>>;
export type ChainStep = { type: string; params: Record<string, number> };
export type EffectPreset = { name: string; builtin: boolean; chain: ChainStep[] };
export type ExportMeta = { formats: ExportFormat[]; sample_rates: number[]; presets: EffectPreset[]; effects: EffectSchema };
export type ExportOptions = { format: string; sampleRate: string; normalize: boolean; preset: string; chain?: ChainStep[]; preview?: boolean };
export type BundleOptions = { formats: string[]; stems: boolean; srt: boolean };
export type EffectsApplyResult = { stamp: string; files: Record<string, string> };

export function exportPath(stamp: string, o: ExportOptions): string {
  const q = new URLSearchParams({ format: o.format });
  if (o.sampleRate) q.set("sample_rate", o.sampleRate);
  q.set("normalize", String(o.normalize));
  if (o.chain?.length) q.set("effects", JSON.stringify(o.chain));
  else if (o.preset) q.set("preset", o.preset);
  if (o.preview) q.set("preview", "true");
  return `/api/history/${encodeURIComponent(stamp)}/export?${q}`;
}
export function bundlePath(stamp: string, o: BundleOptions): string {
  const q = new URLSearchParams({ formats: o.formats.join(",") || "wav", stems: String(o.stems), srt: String(o.srt) });
  return `/api/history/${encodeURIComponent(stamp)}/bundle?${q}`;
}

// ---- Agent voice bindings ----
export type Bindings = { bindings: Record<string, string> };

// Run last, once every helper above is initialised.
migrateKey();
connectFromHash();
