"use client";
import { KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { AssistantStatus, ChatEvent, DOCS_URL, get, send, Source, streamSSE } from "@/lib/api";
import { Markdown } from "@/lib/markdown";
import { ConfirmButton, CopyButton, SmallButton, btn } from "@/components/controls";
import { cx } from "@/components/ui";

type Msg = { id: string; role: "user" | "assistant"; content: string; sources?: Source[]; mode?: "llm" | "extractive"; model?: string | null; error?: string; stopped?: boolean };
const KEY = "voice-cloner.assistant.v1", KEEP = 60;
const STARTERS = [
  "How do I clone a voice from a short clip?",
  "Why does my Urdu render sound wrong, and how do I fix it?",
  "What does the Max quality setting change?",
  "How do I connect Claude or Codex to this app?",
];
const uid = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36);

function Banner({ st, err, onReindex, busy }: { st: AssistantStatus | null; err: string | null; onReindex: () => void; busy: boolean }) {
  if (err) return <p role="status" className="rounded-xl border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">Couldn’t check the assistant ({err}). Make sure the API is running, then reload.</p>;
  if (!st) return <p role="status" className="rounded-xl border border-line bg-panel px-4 py-3 text-sm text-mute">Checking the assistant…</p>;
  const llm = st.backend !== "extractive", live = llm && st.reachable;
  return (
    <div className={cx("flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-xl border px-4 py-3", live ? "border-accent/40 bg-accent-dim/20" : "border-line bg-panel")}>
      <div className="min-w-0 flex-1 basis-72 text-sm">
        <p className="flex items-center gap-2 font-medium">
          <span aria-hidden className={cx("size-2 shrink-0 rounded-full", live ? "bg-accent" : "bg-warn")} />
          {live ? <>Local model connected <span className="font-normal text-mute">· {st.backend}{st.model ? ` · ${st.model}` : ""}</span></>
            : llm ? <>{st.backend} is set up but not reachable</>
            : <>Docs-only mode</>}
        </p>
        <p className="mt-1 text-xs leading-relaxed text-mute">
          {live ? "Answers are written by your own model from the passages it finds in the documentation. Nothing leaves your machine."
            : llm ? "Answers fall back to quoted documentation until the model is back. "
            : "Answers are quoted straight from the documentation. No language model is connected. "}
          {!live && st.hint}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-mute">
        <span>{st.docs} documents, {st.chunks} passages{st.embeddings ? ", semantic search on" : ""}</span>
        <button type="button" onClick={onReindex} disabled={busy} className="min-h-11 underline hover:text-text disabled:opacity-50 sm:min-h-8">{busy ? "Reindexing…" : "Reindex docs"}</button>
        <a href={DOCS_URL} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center text-accent underline sm:min-h-8">Read the docs</a>
      </div>
    </div>
  );
}

function Answer({ m, streaming, onRetry }: { m: Msg; streaming: boolean; onRetry: () => void }) {
  const [open, setOpen] = useState<number | null>(null);
  const sources = m.sources ?? [];
  const waiting = streaming && !m.content;
  const quote = useRef<HTMLQuoteElement>(null);
  useEffect(() => { if (open !== null) quote.current?.scrollIntoView({ block: "nearest" }); }, [open]);
  return (
    <article aria-label="Assistant answer" className="max-w-3xl text-[15px]">
      {waiting && <p className="text-sm text-mute">{sources.length ? "Writing the answer…" : "Searching the documentation…"}</p>}
      {m.content && <Markdown text={m.content} onCite={n => n >= 1 && n <= sources.length && setOpen(o => (o === n - 1 ? null : n - 1))} />}
      {m.stopped && <p className="mt-2 text-xs text-mute">Stopped before the end.</p>}
      {m.error && (
        <div className="mt-2 space-y-2">
          <p role="alert" className="rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">{m.error}</p>
          <SmallButton onClick={onRetry}>Try again</SmallButton>
        </div>
      )}
      {sources.length > 0 && (
        <div className="mt-4">
          <p className="mb-2 text-xs text-mute">Sources</p>
          <div className="flex flex-wrap gap-2">
            {sources.map((s, i) => (
              <button key={s.id + i} type="button" aria-expanded={open === i} onClick={() => setOpen(o => (o === i ? null : i))}
                className={cx("inline-flex min-h-11 max-w-full items-center gap-2 rounded-lg border px-3 text-start text-xs transition sm:min-h-8", open === i ? "border-accent bg-accent-dim/30" : "border-line bg-raise hover:border-mute")}>
                <span className="shrink-0 text-accent">[{i + 1}]</span><span className="truncate" title={s.title}>{(s.heading && s.heading !== s.title ? s.heading.split(" > ").pop() : s.title) || s.source}</span>
              </button>
            ))}
          </div>
          {open !== null && sources[open] && (
            <blockquote ref={quote} dir="auto" className="mt-2 max-w-3xl rounded-lg border border-line bg-raise p-3 text-sm leading-relaxed">
              <p className="mb-1.5 text-xs text-mute" dir="ltr">{sources[open].source}{sources[open].heading ? ` · ${sources[open].heading}` : ""}</p>
              <p className="whitespace-pre-wrap">{sources[open].text}</p>
            </blockquote>
          )}
        </div>
      )}
      {!streaming && m.content && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1">
          <CopyButton text={m.content} label="Copy answer" ariaLabel="Copy answer" tone="quiet" className="!px-0" />
          <span className="text-xs text-mute">{m.mode === "llm" ? `Written by ${m.model ?? "your local model"}` : m.mode === "extractive" ? "Quoted from the docs" : ""}</span>
        </div>
      )}
    </article>
  );
}

export default function Assistant() {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [ready, setReady] = useState(false);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [st, setSt] = useState<AssistantStatus | null>(null);
  const [stErr, setStErr] = useState<string | null>(null);
  const [reindexing, setReindexing] = useState(false);
  const ac = useRef<AbortController | null>(null);
  const list = useRef<HTMLDivElement>(null), box = useRef<HTMLTextAreaElement>(null);
  const stick = useRef(true);
  const msgsRef = useRef(msgs); msgsRef.current = msgs;

  const loadStatus = useCallback(() => get<AssistantStatus>("/api/assistant/status").then(s => { setSt(s); setStErr(null); }).catch(e => setStErr(e instanceof Error ? e.message : String(e))), []);
  useEffect(() => { void loadStatus(); }, [loadStatus]);
  useEffect(() => {
    try { const raw = localStorage.getItem(KEY); if (raw) setMsgs((JSON.parse(raw) as Msg[]).map(m => ({ ...m, error: m.error ?? undefined }))); } catch { /* private mode or bad data */ }
    setReady(true);
  }, []);
  useEffect(() => {
    if (!ready || streaming) return;
    try { msgs.length ? localStorage.setItem(KEY, JSON.stringify(msgs.slice(-KEEP))) : localStorage.removeItem(KEY); } catch { /* storage full */ }
  }, [msgs, ready, streaming]);
  useEffect(() => () => ac.current?.abort(), []);
  useEffect(() => { const el = list.current; if (el && stick.current) el.scrollTop = el.scrollHeight; }, [msgs]);
  useEffect(() => { const el = box.current; if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 168)}px`; } }, [input]);

  const patch = (id: string, f: (m: Msg) => Msg) => setMsgs(ms => ms.map(m => (m.id === id ? f(m) : m)));

  const ask = useCallback(async (history: Msg[]) => {
    const id = uid(), ctl = new AbortController();
    ac.current = ctl; stick.current = true;
    setMsgs([...history, { id, role: "assistant", content: "" }]);
    setStreaming(true);
    let finished = false;
    try {
      await streamSSE<ChatEvent>("/api/assistant/chat", { messages: history.slice(-12).map(({ role, content }) => ({ role, content })), k: 5, stream: true }, e => {
        if (e.type === "sources") patch(id, m => ({ ...m, sources: e.sources }));
        else if (e.type === "token") patch(id, m => ({ ...m, content: m.content + e.text }));
        else if (e.type === "done") { finished = true; patch(id, m => ({ ...m, mode: e.mode, model: e.model })); }
        else if (e.type === "error") { finished = true; patch(id, m => ({ ...m, error: e.message })); }
      }, ctl.signal);
      if (!finished) patch(id, m => (m.content || m.error ? m : { ...m, error: "The assistant sent no answer. Try asking again." }));
    } catch (e) {
      if (ctl.signal.aborted) patch(id, m => ({ ...m, stopped: true }));
      else patch(id, m => ({ ...m, error: e instanceof Error ? e.message : String(e) }));
    } finally { setStreaming(false); ac.current = null; box.current?.focus(); }
  }, []);

  const submit = (text = input) => {
    const q = text.trim(); if (!q || streaming) return;
    setInput("");
    void ask([...msgsRef.current.filter(m => !(m.role === "assistant" && !m.content && m.error)), { id: uid(), role: "user", content: q }]);
  };
  const retry = (id: string) => {
    const i = msgsRef.current.findIndex(m => m.id === id);
    if (i > 0 && !streaming) void ask(msgsRef.current.slice(0, i));
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
  };
  const reindex = async () => { setReindexing(true); try { await send("/api/assistant/reindex"); await loadStatus(); } catch (e) { setStErr(e instanceof Error ? e.message : String(e)); } finally { setReindexing(false); } };

  return (
    <div className="space-y-4">
      <Banner st={st} err={stErr} onReindex={() => void reindex()} busy={reindexing} />
      <section aria-label="Chat with the assistant" className="flex h-[calc(100dvh-17rem)] min-h-[26rem] flex-col rounded-xl border border-line bg-panel sm:h-[min(72dvh,46rem)]">
        <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2">
          <h2 className="text-sm font-semibold">Ask about Voice Cloner</h2>
          {msgs.length > 0 && <ConfirmButton label="Clear chat" confirmLabel="Yes, clear it" onConfirm={() => { ac.current?.abort(); setMsgs([]); }} disabled={streaming} />}
        </div>
        <div ref={list} role="log" aria-label="Conversation" aria-live="polite" aria-busy={streaming} tabIndex={0}
          onScroll={e => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}
          className="flex-1 space-y-6 overflow-y-auto px-4 py-5 sm:px-6">
          {ready && msgs.length === 0 && (
            <div className="max-w-2xl">
              <p className="text-base font-medium">What do you want to know?</p>
              <p className="mt-1 text-sm text-mute">Ask about recording a good reference, fixing a weak sentence, exporting, training or connecting an AI assistant. Answers cite the documentation they came from.</p>
              <ul className="mt-5 grid gap-2 sm:grid-cols-2">
                {STARTERS.map(q => (
                  <li key={q}><button type="button" onClick={() => submit(q)} className="min-h-11 w-full rounded-lg border border-line bg-raise px-3.5 py-2.5 text-start text-sm leading-snug transition hover:border-mute">{q}</button></li>
                ))}
              </ul>
            </div>
          )}
          {msgs.map((m, i) => m.role === "user" ? (
            <div key={m.id} className="flex justify-end">
              <p dir="auto" className="max-w-[85%] whitespace-pre-wrap rounded-xl bg-raise px-4 py-2.5 text-[15px] leading-relaxed sm:max-w-[70%]"><span className="sr-only">You: </span>{m.content}</p>
            </div>
          ) : <Answer key={m.id} m={m} streaming={streaming && i === msgs.length - 1} onRetry={() => retry(m.id)} />)}
        </div>
        <form onSubmit={e => { e.preventDefault(); submit(); }} className="border-t border-line p-3 sm:p-4">
          <div className="flex items-end gap-2">
            <textarea ref={box} value={input} onChange={e => setInput(e.target.value)} onKeyDown={onKey} dir="auto" rows={1} aria-label="Ask the assistant" aria-describedby="assistant-keys"
              placeholder="Ask a question…" className="max-h-44 min-h-11 flex-1 resize-none rounded-lg border border-line bg-raise px-3 py-2.5 text-[15px] text-text placeholder:text-mute/60" />
            {streaming
              ? <button type="button" onClick={() => ac.current?.abort()} className={btn("danger", "shrink-0")}>Stop</button>
              : <button type="submit" disabled={!input.trim()} className={btn("accent", "shrink-0")}>Send</button>}
          </div>
          <p id="assistant-keys" className="mt-2 text-xs text-mute">Enter sends, Shift+Enter adds a line. This chat is kept in this browser only.</p>
        </form>
      </section>
    </div>
  );
}
