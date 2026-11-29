const API_KEY_URL = "voice-cloner.api";
const DEFAULT_API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const cleanBase = (v: string) => { try { const u = new URL(v.trim()); return /^https?:$/.test(u.protocol) ? u.origin : ""; } catch { return ""; } };
/** Where the backend is: an address saved in this browser (Settings, or a connect link) wins over the build-time default. */
export const apiBase = (): string => {
  if (typeof window === "undefined") return DEFAULT_API;
  try { return cleanBase(localStorage.getItem(API_KEY_URL) ?? "") || DEFAULT_API; } catch { return DEFAULT_API; }
};
export const setApiBase = (v: string) => { try { const c = cleanBase(v); c ? localStorage.setItem(API_KEY_URL, c) : localStorage.removeItem(API_KEY_URL); } catch { /* private mode */ } };

/** `/#api=https://…&key=…` (printed by `python -m voice_cloner up`) configures this browser once, then the fragment is removed. */
function connectFromHash() {
  if (typeof window === "undefined" || !window.location.hash.includes("api=")) return;
  const q = new URLSearchParams(window.location.hash.slice(1));
  const api = cleanBase(q.get("api") ?? "");
  if (api) {
    setApiBase(api);
    const key = q.get("key"); if (key) { try { localStorage.setItem("voice-cloner.apikey", key.trim()); } catch { /* private mode */ } }
  }
  history.replaceState(null, "", window.location.pathname + window.location.search);
}
connectFromHash();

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

const SESSION_KEY = "voice-cloner.session", APIKEY_KEY = "voice-cloner.apikey";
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
export const getApiKey = () => (typeof window === "undefined" ? "" : store.get(APIKEY_KEY) ?? "");
export const setApiKey = (k: string) => store.set(APIKEY_KEY, k.trim());

const headers = (extra: Record<string, string> = {}): Record<string, string> => {
  const h: Record<string, string> = { ...extra, "X-Session": sessionId() };
  const k = getApiKey(); if (k) h["X-API-Key"] = k;
  return h;
};

/** A URL the browser fetches itself (audio tags, downloads, EventSource) can't send headers, so session and key ride in the query. */
export function asset(path: string): string {
  const q = new URLSearchParams({ session: sessionId() }); const k = getApiKey(); if (k) q.set("key", k);
  return `${apiBase()}${path}${path.includes("?") ? "&" : "?"}${q}`;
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

export const get = <T,>(path: string) => fetch(apiBase() + path, { cache: "no-store", headers: headers() }).then(r => parse<T>(r));
export const send = <T,>(path: string, body?: unknown, method = "POST") =>
  fetch(apiBase() + path, { method, headers: headers({ "Content-Type": "application/json" }), body: body === undefined ? undefined : JSON.stringify(body) }).then(r => parse<T>(r));
export const upload = <T,>(path: string, form: FormData) => fetch(apiBase() + path, { method: "POST", headers: headers(), body: form }).then(r => parse<T>(r));
export const cancelJob = (jobId: string) => send<{ status: string }>(`/api/jobs/${jobId}/cancel`);

/** Subscribe to a job's Server-Sent Events. Returns a function that stops listening. */
export function listen(jobId: string, onEvent: (e: JobEvent) => void): () => void {
  const es = new EventSource(asset(`/api/jobs/${jobId}/events`));
  let finished = false;
  es.onmessage = m => {
    const e = JSON.parse(m.data) as JobEvent;
    onEvent(e);
    if (e.type === "done" || e.type === "error") { finished = true; es.close(); }
  };
  es.onerror = () => {
    if (finished) return;
    es.close();
    onEvent({ type: "error", message: "Lost connection to the API. Is `python -m voice_cloner api` still running?" });
  };
  return () => { finished = true; es.close(); };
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
  const r = await fetch(apiBase() + path, { method: "POST", signal, headers: headers({ "Content-Type": "application/json", Accept: "text/event-stream" }), body: JSON.stringify(body) });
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
