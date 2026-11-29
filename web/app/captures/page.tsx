"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Capture, get, send, TranscribeLanguage, TranscribeResult, upload } from "@/lib/api";
import { sendToStudio } from "@/lib/draft";
import { clock, Recording, useRecorder } from "@/lib/useRecorder";
import { useJob } from "@/lib/useJob";
import { useApp } from "@/lib/store";
import { show, useT } from "@/lib/i18n";
import { AssetAudio } from "@/components/Asset";
import { Check, ConfirmButton, Consent, LevelMeter, SmallButton, btn, tall } from "@/components/controls";
import { Button, Card, ErrorBox, Field, Input, Progress, Select, cx } from "@/components/ui";

const CAP = 30 * 60;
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
  const { t } = useT(); const x = t.captures;
  const [text, setText] = useState(c.text);
  const [title, setTitle] = useState(c.title);
  const [panel, setPanel] = useState<null | "rename" | "again" | "voice">(null);
  const [lang, setLang] = useState<TranscribeLanguage>("Auto");
  const [vName, setVName] = useState("");
  const [vLang, setVLang] = useState<"Urdu" | "English">(c.language === "English" || c.language === "en" ? "English" : "Urdu");
  const [denoise, setDenoise] = useState(true);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const again = useJob<TranscribeResult>();
  const promote = useJob<unknown>();
  const dirty = text !== c.text;
  useEffect(() => { setText(c.text); }, [c.text]);
  useEffect(() => { setTitle(c.title); }, [c.title]);
  useEffect(() => { if (again.result) { setNote(x.updated); setPanel(null); onChanged(); } }, [again.result]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (promote.result !== null) { setNote(x.voiceCreated(vName.trim())); setPanel(null); void refresh(); } }, [promote.result]); // eslint-disable-line react-hooks/exhaustive-deps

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
  const toggle = (p: typeof panel) => { setPanel(x => (x === p ? null : p)); setErr(null); if (p === "voice" && !vName) setVName((c.title || "capture").replace(/\s+/g, "-").replace(/[^\w-]/g, "").slice(0, 30) || x.untitledVoice); };
  const label = c.title || c.text.trim().slice(0, 48) || x.untitled;
  const job = again.running ? again : promote.running ? promote : null;

  return (
    <li>
      <article aria-label={label} className="rounded-xl border border-line bg-panel p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
          <div className="min-w-0 flex-1">
            <h3 dir="auto" className="urdu truncate text-base font-medium" title={label}>{label}</h3>
            <p className="mt-0.5 text-xs text-mute">{[x.source[c.source] ?? c.source, when(c.created), c.duration ? `${c.duration.toFixed(1)} s` : "", show(t.lang, c.language)].filter(Boolean).join(" · ")}</p>
          </div>
          <button type="button" aria-pressed={c.favorite} onClick={() => void put({ favorite: !c.favorite })} disabled={busy}
            className={cx("inline-flex min-h-11 items-center gap-1.5 rounded-lg px-2.5 text-sm transition sm:min-h-9", c.favorite ? "text-warn" : "text-mute hover:text-text")}>
            <Star on={c.favorite} />{x.favorite}
          </button>
        </div>
        <AssetAudio controls preload="none" className="mt-3 w-full" path={`/api/captures/${encodeURIComponent(c.id)}/audio`} aria-label={x.audioOf(label)} />
        <label className="mt-3 block text-xs text-mute">
          <span className="mb-1.5 block font-medium">{x.transcript}</span>
          <textarea value={text} onChange={e => setText(e.target.value)} dir="auto" rows={3} placeholder={x.noSpeechPh}
            className="urdu w-full resize-y rounded-lg border border-line bg-raise p-3 text-sm text-text placeholder:text-mute/60" />
        </label>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {dirty && <>
            <button type="button" className={btn("accent")} disabled={busy} onClick={() => void put({ text }, x.updated)}>{x.saveChanges}</button>
            <SmallButton tone="quiet" onClick={() => setText(c.text)}>{x.undo}</SmallButton>
          </>}
          <SmallButton onClick={() => { sendToStudio(text); location.assign("/"); }} disabled={!text.trim()}>{x.toStudio}</SmallButton>
          <SmallButton onClick={() => toggle("voice")} aria-expanded={panel === "voice"}>{x.useVoice}</SmallButton>
          <SmallButton onClick={() => toggle("again")} aria-expanded={panel === "again"}>{x.again}</SmallButton>
          <SmallButton onClick={() => toggle("rename")} aria-expanded={panel === "rename"}>{x.rename}</SmallButton>
          <ConfirmButton label={x.del} ariaLabel={x.delAria(label)} confirmLabel={x.yesDel} onConfirm={() => void del()} disabled={busy} />
        </div>

        {panel === "rename" && (
          <form className="mt-3 flex flex-wrap items-end gap-2 rounded-lg border border-line bg-raise/60 p-3" onSubmit={e => { e.preventDefault(); void put({ title: title.trim() }, x.renamed).then(() => setPanel(null)); }}>
            <div className="min-w-48 flex-1"><Field label={x.title}><Input value={title} onChange={e => setTitle(e.target.value)} dir="auto" maxLength={120} className={tall} /></Field></div>
            <button type="submit" className={btn("accent")} disabled={busy}>{x.saveTitle}</button>
          </form>
        )}
        {panel === "again" && (
          <form className="mt-3 flex flex-wrap items-end gap-2 rounded-lg border border-line bg-raise/60 p-3" onSubmit={e => { e.preventDefault(); void again.start(() => send(`/api/captures/${encodeURIComponent(c.id)}/retranscribe`, { language: lang })); }}>
            <div className="min-w-40"><Field label={x.langSpoken}><Select value={lang} onChange={e => setLang(e.target.value as TranscribeLanguage)} className={tall}>{LANGS.map(l => <option key={l} value={l}>{show(t.lang, l)}</option>)}</Select></Field></div>
            <button type="submit" className={btn("accent")} disabled={again.running}>{x.transcribeAgain}</button>
            <p className="basis-full text-xs text-mute">{x.replaces}</p>
          </form>
        )}
        {panel === "voice" && (
          <form className="mt-3 space-y-3 rounded-lg border border-line bg-raise/60 p-3" onSubmit={e => { e.preventDefault(); void promote.start(() => send(`/api/captures/${encodeURIComponent(c.id)}/promote`, { name: vName.trim(), language: vLang, denoise, consent: true })); }}>
            <p className="text-xs text-mute">{x.voiceIntro}</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={x.voiceName}><Input value={vName} onChange={e => setVName(e.target.value)} className={tall} placeholder={x.namePh} dir="auto" /></Field>
              <Field label={x.clipLang}><Select value={vLang} onChange={e => setVLang(e.target.value as "Urdu" | "English")} className={tall}><option value="Urdu">{show(t.lang, "Urdu")}</option><option value="English">{show(t.lang, "English")}</option></Select></Field>
            </div>
            <Check checked={denoise} onChange={setDenoise} label={x.clean} />
            <Consent checked={consent} onChange={setConsent} />
            <button type="submit" className={btn("accent")} disabled={!vName.trim() || !consent || promote.running}>{promote.running ? x.creating : x.create}</button>
          </form>
        )}
        {job && <div className="mt-3"><Progress frac={job.frac} desc={job.desc} running={job.running} onCancel={job.cancel} cancelling={job.cancelling} /></div>}
        <div className="mt-3 space-y-2">
          <ErrorBox message={err ?? again.error ?? promote.error} />
          {note && <p role="status" className="text-sm text-accent">{note} {note === x.voiceCreated(vName.trim()) && <Link href="/" className="underline">{x.openStudio}</Link>}</p>}
        </div>
      </article>
    </li>
  );
}

export default function Captures() {
  const [items, setItems] = useState<Capture[] | null>(null);
  const { t } = useT(); const x = t.captures;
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
  useEffect(() => { if (tx.result) { setDone(tx.result.text.trim() ? x.savedLib : x.savedNoSpeech); setClip(null); void load(); } }, [tx.result, load]);

  const submit = () => {
    if (!clip) return;
    const form = new FormData();
    form.append("file", clip.blob, clip.name); form.append("language", lang); form.append("source", clip.source); form.append("save", "true");
    void tx.start(() => upload("/api/transcribe", form));
  };
  const pickFile = (f?: File) => {
    if (!f) return;
    setFileErr(null); setDone(null);
    if (!/^(audio|video)\//.test(f.type) && !/\.(wav|mp3|m4a|ogg|opus|flac|webm|mp4|aac)$/i.test(f.name)) { setFileErr(x.notAudio); return; }
    setClip({ blob: f, name: f.name, source: "upload" });
  };

  const recording = rec.state === "recording";
  const shown = (items ?? []).filter(i => !favOnly || i.favorite);

  return (
    <>
      <Card title={x.recTitle} hint={x.recHint}>
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              {recording
                ? <button type="button" onClick={rec.stop} className={btn("danger", "gap-2 font-semibold")}><span aria-hidden className="size-2.5 rounded-sm bg-bad" />{x.stopRec}</button>
                : <button type="button" onClick={() => void rec.start()} disabled={rec.state === "asking" || tx.running} className={btn("accent")}>{rec.state === "asking" ? x.waiting : x.startRec}</button>}
              <p className="text-sm tabular-nums text-mute" role="timer" aria-label={x.recTime} dir="ltr">{clock(recording ? rec.elapsed : 0)} <span className="text-mute/70">/ {clock(CAP)}</span></p>
            </div>
            <LevelMeter level={rec.level} active={recording} />
            <p role="status" aria-live="polite" className="text-xs text-mute">
              {rec.capped ? x.capped : recording ? x.recNow : x.tip}
            </p>
            <ErrorBox message={rec.error} />
          </div>
          <div className="space-y-3">
            <Field label={x.file}>
              <input ref={fileIn} type="file" accept="audio/*,video/*" onChange={e => { pickFile(e.target.files?.[0]); e.target.value = ""; }}
                className="block w-full text-sm text-mute file:me-3 file:min-h-11 file:rounded-lg file:border-0 file:bg-raise file:px-3 file:py-2 file:text-text sm:file:min-h-9" />
            </Field>
            <Field label={x.langSpoken}><Select value={lang} onChange={e => setLang(e.target.value as TranscribeLanguage)} className={tall}>{LANGS.map(l => <option key={l} value={l}>{show(t.lang, l)}</option>)}</Select></Field>
            <ErrorBox message={fileErr} />
          </div>
        </div>

        {clip && (
          <div className="mt-5 space-y-3 rounded-lg border border-line bg-raise/60 p-3 sm:p-4">
            <p className="text-sm"><bdi className="font-medium">{clip.source === "mic" ? x.newRec : clip.name}</bdi>{clip.seconds ? <span className="text-mute"> · {clock(clip.seconds)}</span> : null}</p>
            {clipUrl && <audio controls src={clipUrl} className="w-full" aria-label={x.clipAria} />}
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={submit} disabled={tx.running} className="min-h-11 sm:min-h-9">{tx.running ? x.transcribing : x.transcribe}</Button>
              <SmallButton tone="quiet" onClick={() => setClip(null)} disabled={tx.running}>{x.discard}</SmallButton>
            </div>
          </div>
        )}
        <div className="mt-4 space-y-2">
          <Progress frac={tx.frac} desc={tx.desc} running={tx.running} onCancel={tx.cancel} cancelling={tx.cancelling} />
          <ErrorBox message={tx.error} />
          {done && <p role="status" className="text-sm text-accent">{done}</p>}
        </div>
      </Card>

      <section aria-label={x.library} className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold">{x.library}{items ? <span className="ms-2 font-normal text-mute">{items.length}</span> : null}</h2>
          {!!items?.some(i => i.favorite) && <Check checked={favOnly} onChange={setFavOnly} label={x.favOnly} />}
        </div>
        {!items && !loadErr && <p role="status" className="text-sm text-mute">{x.loading}</p>}
        {loadErr && <div className="space-y-2"><ErrorBox message={x.loadErr(loadErr)} /><SmallButton onClick={() => void load()}>{t.common.tryAgain}</SmallButton></div>}
        {items?.length === 0 && <Card><p className="text-sm text-mute">{x.empty}</p></Card>}
        {items && items.length > 0 && shown.length === 0 && <Card><p className="text-sm text-mute">{x.noFav}</p></Card>}
        <ul className="space-y-4">
          {shown.map(c => <CaptureRow key={c.id} c={c} onChanged={() => void load()} onGone={id => setItems(v => v?.filter(x => x.id !== id) ?? v)} />)}
        </ul>
      </section>
    </>
  );
}
