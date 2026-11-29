"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { asset, Capture, get, send, TranscribeLanguage, TranscribeResult, upload } from "@/lib/api";
import { sendToStudio } from "@/lib/draft";
import { clock, Recording, useRecorder } from "@/lib/useRecorder";
import { useJob } from "@/lib/useJob";
import { useApp } from "@/lib/store";
import { Check, ConfirmButton, LevelMeter, SmallButton, btn, tall } from "@/components/controls";
import { Button, Card, ErrorBox, Field, Input, Progress, Select, cx } from "@/components/ui";

const CAP = 30 * 60;
const SOURCE: Record<string, string> = { mic: "Microphone", upload: "Upload", dictation: "Dictation" };
const LANGS: TranscribeLanguage[] = ["Auto", "Urdu", "English"];
const when = (c: number | string) => {
  const d = typeof c === "number" ? new Date(c < 1e12 ? c * 1000 : c) : new Date(c);
  return isNaN(d.getTime()) ? "" : d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
};
const ts = (c: number | string) => { const d = typeof c === "number" ? c : Date.parse(c); return isNaN(d) ? 0 : d; };
const errMsg = (e: unknown) => (e instanceof Error ? e.message : String(e));

type Clip = { blob: Blob; name: string; source: "mic" | "upload"; seconds?: number };

function Star({ on }: { on: boolean }) {
  return <svg aria-hidden viewBox="0 0 20 20" className="size-4"><path d="m10 2.5 2.3 4.9 5.2.7-3.8 3.7.9 5.2L10 14.5l-4.6 2.5.9-5.2L2.5 8.1l5.2-.7z" fill={on ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" /></svg>;
}

function CaptureRow({ c, onChanged, onGone }: { c: Capture; onChanged: () => void; onGone: (id: string) => void }) {
  const { refresh } = useApp();
  const [text, setText] = useState(c.text);
  const [title, setTitle] = useState(c.title);
  const [panel, setPanel] = useState<null | "rename" | "again" | "voice">(null);
  const [lang, setLang] = useState<TranscribeLanguage>("Auto");
  const [vName, setVName] = useState("");
  const [vLang, setVLang] = useState<"Urdu" | "English">(c.language === "English" || c.language === "en" ? "English" : "Urdu");
  const [denoise, setDenoise] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const again = useJob<TranscribeResult>();
  const promote = useJob<unknown>();
  const dirty = text !== c.text;
  useEffect(() => { setText(c.text); }, [c.text]);
  useEffect(() => { setTitle(c.title); }, [c.title]);
  useEffect(() => { if (again.result) { setNote("Transcript updated."); setPanel(null); onChanged(); } }, [again.result]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (promote.result !== null) { setNote(`Voice “${vName.trim()}” created. Pick it in Studio.`); setPanel(null); void refresh(); } }, [promote.result]); // eslint-disable-line react-hooks/exhaustive-deps

  const put = async (body: Partial<Pick<Capture, "text" | "title" | "favorite">>, done?: string) => {
    setBusy(true); setErr(null); setNote(null);
    try { await send(`/api/captures/${encodeURIComponent(c.id)}`, body, "PUT"); if (done) setNote(done); onChanged(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };
  const del = async () => {
    setBusy(true); setErr(null);
    try { await send(`/api/captures/${encodeURIComponent(c.id)}`, undefined, "DELETE"); onGone(c.id); }
    catch (e) { setErr(errMsg(e)); setBusy(false); }
  };
  const toggle = (p: typeof panel) => { setPanel(x => (x === p ? null : p)); setErr(null); if (p === "voice" && !vName) setVName((c.title || "capture").replace(/\s+/g, "-").replace(/[^\w-]/g, "").slice(0, 30) || "capture-voice"); };
  const label = c.title || c.text.trim().slice(0, 48) || "Untitled capture";
  const job = again.running ? again : promote.running ? promote : null;

  return (
    <li>
      <article aria-label={label} className="rounded-xl border border-line bg-panel p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
          <div className="min-w-0 flex-1">
            <h3 dir="auto" className="urdu truncate text-base font-medium" title={label}>{label}</h3>
            <p className="mt-0.5 text-xs text-mute">{[SOURCE[c.source] ?? c.source, when(c.created), c.duration ? `${c.duration.toFixed(1)} s` : "", c.language].filter(Boolean).join(" · ")}</p>
          </div>
          <button type="button" aria-pressed={c.favorite} onClick={() => void put({ favorite: !c.favorite })} disabled={busy}
            className={cx("inline-flex min-h-11 items-center gap-1.5 rounded-lg px-2.5 text-sm transition sm:min-h-9", c.favorite ? "text-warn" : "text-mute hover:text-text")}>
            <Star on={c.favorite} />Favorite
          </button>
        </div>
        <audio controls preload="none" className="mt-3 w-full" src={asset(`/api/captures/${encodeURIComponent(c.id)}/audio`)} aria-label={`Audio of ${label}`} />
        <label className="mt-3 block text-xs text-mute">
          <span className="mb-1.5 block font-medium">Transcript</span>
          <textarea value={text} onChange={e => setText(e.target.value)} dir="auto" rows={3} placeholder="No speech was found in this clip."
            className="urdu w-full resize-y rounded-lg border border-line bg-raise p-3 text-sm text-text placeholder:text-mute/60" />
        </label>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {dirty && <>
            <button type="button" className={btn("accent")} disabled={busy} onClick={() => void put({ text }, "Transcript updated.")}>Save changes</button>
            <SmallButton tone="quiet" onClick={() => setText(c.text)}>Undo edits</SmallButton>
          </>}
          <SmallButton onClick={() => { sendToStudio(text); location.assign("/"); }} disabled={!text.trim()}>Send to Studio script</SmallButton>
          <SmallButton onClick={() => toggle("voice")} aria-expanded={panel === "voice"}>Use as voice</SmallButton>
          <SmallButton onClick={() => toggle("again")} aria-expanded={panel === "again"}>Re-transcribe</SmallButton>
          <SmallButton onClick={() => toggle("rename")} aria-expanded={panel === "rename"}>Rename</SmallButton>
          <ConfirmButton label="Delete" ariaLabel={`Delete ${label}`} confirmLabel="Yes, delete capture" onConfirm={() => void del()} disabled={busy} />
        </div>

        {panel === "rename" && (
          <form className="mt-3 flex flex-wrap items-end gap-2 rounded-lg border border-line bg-raise/60 p-3" onSubmit={e => { e.preventDefault(); void put({ title: title.trim() }, "Renamed.").then(() => setPanel(null)); }}>
            <div className="min-w-48 flex-1"><Field label="Title"><Input value={title} onChange={e => setTitle(e.target.value)} dir="auto" maxLength={120} className={tall} /></Field></div>
            <button type="submit" className={btn("accent")} disabled={busy}>Save title</button>
          </form>
        )}
        {panel === "again" && (
          <form className="mt-3 flex flex-wrap items-end gap-2 rounded-lg border border-line bg-raise/60 p-3" onSubmit={e => { e.preventDefault(); void again.start(() => send(`/api/captures/${encodeURIComponent(c.id)}/retranscribe`, { language: lang })); }}>
            <div className="min-w-40"><Field label="Language spoken"><Select value={lang} onChange={e => setLang(e.target.value as TranscribeLanguage)} className={tall}>{LANGS.map(l => <option key={l}>{l}</option>)}</Select></Field></div>
            <button type="submit" className={btn("accent")} disabled={again.running}>Transcribe again</button>
            <p className="basis-full text-xs text-mute">Replaces the transcript above, including any edits you made.</p>
          </form>
        )}
        {panel === "voice" && (
          <form className="mt-3 space-y-3 rounded-lg border border-line bg-raise/60 p-3" onSubmit={e => { e.preventDefault(); void promote.start(() => send(`/api/captures/${encodeURIComponent(c.id)}/promote`, { name: vName.trim(), language: vLang, denoise })); }}>
            <p className="text-xs text-mute">Turns this recording and its transcript into a voice you can render with. Fix the transcript first: the words should match what is said.</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Voice name"><Input value={vName} onChange={e => setVName(e.target.value)} className={tall} placeholder="e.g. ali-narrator" /></Field>
              <Field label="Language of the clip"><Select value={vLang} onChange={e => setVLang(e.target.value as "Urdu" | "English")} className={tall}><option>Urdu</option><option>English</option></Select></Field>
            </div>
            <Check checked={denoise} onChange={setDenoise} label="Clean noise before saving" />
            <button type="submit" className={btn("accent")} disabled={!vName.trim() || promote.running}>{promote.running ? "Creating…" : "Create voice"}</button>
          </form>
        )}
        {job && <div className="mt-3"><Progress frac={job.frac} desc={job.desc} running={job.running} onCancel={job.cancel} cancelling={job.cancelling} /></div>}
        <div className="mt-3 space-y-2">
          <ErrorBox message={err ?? again.error ?? promote.error} />
          {note && <p role="status" className="text-sm text-accent">{note} {note.startsWith("Voice") && <Link href="/" className="underline">Open Studio</Link>}</p>}
        </div>
      </article>
    </li>
  );
}

export default function Captures() {
  const [items, setItems] = useState<Capture[] | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [favOnly, setFavOnly] = useState(false);
  const [lang, setLang] = useState<TranscribeLanguage>("Auto");
  const [clip, setClip] = useState<Clip | null>(null);
  const [clipUrl, setClipUrl] = useState("");
  const [fileErr, setFileErr] = useState<string | null>(null);
  const fileIn = useRef<HTMLInputElement>(null);
  const tx = useJob<TranscribeResult>();
  const [done, setDone] = useState<string | null>(null);

  const load = useCallback(() => get<{ items: Capture[] }>("/api/captures").then(r => { setItems([...r.items].sort((a, b) => ts(b.created) - ts(a.created))); setLoadErr(null); }).catch(e => setLoadErr(errMsg(e))), []);
  useEffect(() => { void load(); }, [load]);

  const rec = useRecorder(CAP, (r: Recording) => { setClip({ blob: r.blob, name: `recording.${r.ext}`, source: "mic", seconds: r.seconds }); setDone(null); });
  useEffect(() => { if (!clip) { setClipUrl(""); return; } const u = URL.createObjectURL(clip.blob); setClipUrl(u); return () => URL.revokeObjectURL(u); }, [clip]);
  useEffect(() => { if (tx.result) { setDone(tx.result.text.trim() ? "Saved to your library below." : "Saved, but no speech was found in the clip."); setClip(null); void load(); } }, [tx.result, load]);

  const submit = () => {
    if (!clip) return;
    const form = new FormData();
    form.append("file", clip.blob, clip.name); form.append("language", lang); form.append("source", clip.source); form.append("save", "true");
    void tx.start(() => upload("/api/transcribe", form));
  };
  const pickFile = (f?: File) => {
    if (!f) return;
    setFileErr(null); setDone(null);
    if (!/^(audio|video)\//.test(f.type) && !/\.(wav|mp3|m4a|ogg|opus|flac|webm|mp4|aac)$/i.test(f.name)) { setFileErr("That doesn’t look like an audio file. Use WAV, MP3, M4A, OGG, FLAC or WebM."); return; }
    setClip({ blob: f, name: f.name, source: "upload" });
  };

  const recording = rec.state === "recording";
  const shown = (items ?? []).filter(i => !favOnly || i.favorite);

  return (
    <>
      <Card title="Record or upload" hint="Speak into your microphone or add an audio file. The clip is turned into text and kept in your library, where you can fix the words, use it as a voice, or send it to the Studio script.">
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              {recording
                ? <button type="button" onClick={rec.stop} className={btn("danger", "gap-2 font-semibold")}><span aria-hidden className="size-2.5 rounded-sm bg-bad" />Stop recording</button>
                : <button type="button" onClick={() => void rec.start()} disabled={rec.state === "asking" || tx.running} className={btn("accent")}>{rec.state === "asking" ? "Waiting for permission…" : "Start recording"}</button>}
              <p className="text-sm tabular-nums text-mute" role="timer" aria-label="Recording time">{clock(recording ? rec.elapsed : 0)} <span className="text-mute/70">of {clock(CAP)}</span></p>
            </div>
            <LevelMeter level={rec.level} active={recording} />
            <p role="status" aria-live="polite" className="text-xs text-mute">
              {rec.capped ? "Reached the 30 minute limit, so the recording stopped. Your clip is ready below." : recording ? "Recording. Speak at normal volume; the bar should reach about halfway." : "Quiet room, mouth about a hand’s width from the microphone."}
            </p>
            <ErrorBox message={rec.error} />
          </div>
          <div className="space-y-3">
            <Field label="Audio file">
              <input ref={fileIn} type="file" accept="audio/*,video/*" onChange={e => { pickFile(e.target.files?.[0]); e.target.value = ""; }}
                className="block w-full text-sm text-mute file:mr-3 file:min-h-11 file:rounded-lg file:border-0 file:bg-raise file:px-3 file:py-2 file:text-text sm:file:min-h-9" />
            </Field>
            <Field label="Language spoken"><Select value={lang} onChange={e => setLang(e.target.value as TranscribeLanguage)} className={tall}>{LANGS.map(l => <option key={l}>{l}</option>)}</Select></Field>
            <ErrorBox message={fileErr} />
          </div>
        </div>

        {clip && (
          <div className="mt-5 space-y-3 rounded-lg border border-line bg-raise/60 p-3 sm:p-4">
            <p className="text-sm"><span className="font-medium">{clip.source === "mic" ? "New recording" : clip.name}</span>{clip.seconds ? <span className="text-mute"> · {clock(clip.seconds)}</span> : null}</p>
            {clipUrl && <audio controls src={clipUrl} className="w-full" aria-label="Clip to transcribe" />}
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={submit} disabled={tx.running} className="min-h-11 sm:min-h-9">{tx.running ? "Transcribing…" : "Transcribe and save"}</Button>
              <SmallButton tone="quiet" onClick={() => setClip(null)} disabled={tx.running}>Discard</SmallButton>
            </div>
          </div>
        )}
        <div className="mt-4 space-y-2">
          <Progress frac={tx.frac} desc={tx.desc} running={tx.running} onCancel={tx.cancel} cancelling={tx.cancelling} />
          <ErrorBox message={tx.error} />
          {done && <p role="status" className="text-sm text-accent">{done}</p>}
        </div>
      </Card>

      <section aria-label="Library" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold">Library{items ? <span className="ms-2 font-normal text-mute">{items.length}</span> : null}</h2>
          {!!items?.some(i => i.favorite) && <Check checked={favOnly} onChange={setFavOnly} label="Favorites only" />}
        </div>
        {!items && !loadErr && <p role="status" className="text-sm text-mute">Loading your captures…</p>}
        {loadErr && <div className="space-y-2"><ErrorBox message={`Couldn’t load captures: ${loadErr}`} /><SmallButton onClick={() => void load()}>Try again</SmallButton></div>}
        {items?.length === 0 && <Card><p className="text-sm text-mute">No captures yet. Record a clip or add a file above and its transcript will show up here.</p></Card>}
        {items && items.length > 0 && shown.length === 0 && <Card><p className="text-sm text-mute">None of your captures are favorites yet.</p></Card>}
        <ul className="space-y-4">
          {shown.map(c => <CaptureRow key={c.id} c={c} onChanged={() => void load()} onGone={id => setItems(v => v?.filter(x => x.id !== id) ?? v)} />)}
        </ul>
      </section>
    </>
  );
}
