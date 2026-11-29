export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type ModelInfo = { label: string; id: string; langs: string[] };
export type Status = {
  version: string; gpu: string; languages: string[]; models: ModelInfo[]; auto: string;
  adapters: string[]; voices: string[]; datasets: string[]; quality: string[];
  styles: Record<string, { speed: number; pause: number }>;
  train_presets: Record<string, unknown>; base_adapter: string; busy: boolean;
};
export type Part = { index: number; text: string; spoken: string; sim: number | null; err: number | null; badge: string; model: string };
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

async function parse<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j); } catch { /* keep status text */ }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

export const get = <T,>(path: string) => fetch(API + path, { cache: "no-store" }).then(r => parse<T>(r));
export const send = <T,>(path: string, body?: unknown, method = "POST") =>
  fetch(API + path, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) }).then(r => parse<T>(r));
export const upload = <T,>(path: string, form: FormData) => fetch(API + path, { method: "POST", body: form }).then(r => parse<T>(r));

/** Subscribe to a job's Server-Sent Events. Returns a function that stops listening. */
export function listen(jobId: string, onEvent: (e: JobEvent) => void): () => void {
  const es = new EventSource(`${API}/api/jobs/${jobId}/events`);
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
