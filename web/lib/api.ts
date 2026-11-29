export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type ModelInfo = { label: string; id: string; langs: string[] };
export type Status = {
  version: string; gpu: string; languages: string[]; models: ModelInfo[]; auto: string;
  adapters: string[]; voices: string[]; datasets: string[]; quality: string[];
  styles: Record<string, { speed: number; pause: number }>;
  train_presets: Record<string, unknown>; base_adapter: string; busy: boolean;
};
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
  return `${API}${path}${path.includes("?") ? "&" : "?"}${q}`;
}

async function parse<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j); } catch { /* keep status text */ }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

export const get = <T,>(path: string) => fetch(API + path, { cache: "no-store", headers: headers() }).then(r => parse<T>(r));
export const send = <T,>(path: string, body?: unknown, method = "POST") =>
  fetch(API + path, { method, headers: headers({ "Content-Type": "application/json" }), body: body === undefined ? undefined : JSON.stringify(body) }).then(r => parse<T>(r));
export const upload = <T,>(path: string, form: FormData) => fetch(API + path, { method: "POST", headers: headers(), body: form }).then(r => parse<T>(r));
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
