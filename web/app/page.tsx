"use client";
import { useEffect, useRef, useState } from "react";
import { asset, RenderResult, send } from "@/lib/api";
import { takeHandoff, useDraft } from "@/lib/draft";
import EffectsPanel from "@/components/EffectsPanel";
import ExportMenu from "@/components/ExportMenu";
import MicButton from "@/components/MicButton";
import Waveform from "@/components/Waveform";
import { renderBody, useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import VoiceBar from "@/components/VoiceBar";
import { BADGE, Button, Card, ErrorBox, Field, Progress, Select, Slider, Toggle, cx } from "@/components/ui";

export default function Studio() {
  const { status, s, set, refresh } = useApp();
  const [text, setText] = useState("");
  const [batch, setBatch] = useState(false);
  const job = useJob<RenderResult>();
  const retake = useJob<RenderResult>();
  const zip = useJob<{ zip: string; summary: string }>();
  const [sel, setSel] = useState(1);
  const [fix, setFix] = useState("");
  const [rev, setRev] = useState(0);
  const result = retake.result ?? job.result;
  const busy = job.running || retake.running || zip.running;
  const urdu = s.language === "Urdu";
  const draft = useDraft(text, setText);
  const scriptBox = useRef<HTMLTextAreaElement>(null);
  const [fx, setFx] = useState(false);
  // Text sent from Captures arrives through the saved draft; fill the script with it once.
  useEffect(() => { if (takeHandoff()) { try { const d = JSON.parse(localStorage.getItem("voice-cloner.draft.v1") ?? "null"); if (d?.text) setText(d.text); } catch { /* ignore */ } } }, []);
  const ready = !!status && !!s.voice && text.trim().length > 0;

  const render = () => {
    if (batch) void zip.start(() => send("/api/batch", { ...renderBody(s, status), scripts: text }));
    else void job.start(() => send("/api/generate", { ...renderBody(s, status), text })).then(() => { setSel(1); retake.reset(); });
  };
  const part = result?.parts.find(p => p.index === sel);
  const doRetake = () => void retake.start(() => send("/api/retake", { index: sel, text: fix || part?.text || "" }));
  useEffect(() => { if (retake.result) setRev(r => r + 1); }, [retake.result]);
  const stamp = result?.stamp, partText = part?.text;
  useEffect(() => { setFix(partText ?? ""); }, [stamp, sel, partText]);

  return (
    <>
      <VoiceBar />
      <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
        <Card title="Script" hint={batch ? "Separate scripts with a line containing only ---. One zip comes back." : "Blank line = new paragraph. Sentences are rendered, judged and retried individually."}>
          <textarea ref={scriptBox} value={text} onChange={e => setText(e.target.value)} dir={urdu ? "rtl" : "ltr"} rows={10} aria-label="Script"
            placeholder={urdu ? "یہاں اپنا اسکرپٹ لکھیں…" : "Write your script here…"}
            className={cx("w-full resize-y rounded-lg border border-line bg-raise p-3 text-text placeholder:text-mute/60", urdu && "urdu")} />
          <MicButton className="mt-3" target={scriptBox} value={text} onChange={setText} language={s.language} label="Dictate" />
          <div className="mt-4 flex flex-wrap items-center gap-4">
            <Button onClick={render} disabled={!ready || busy}>{busy ? "Rendering…" : batch ? "Render batch" : "Render"}</Button>
            <Toggle checked={batch} onChange={setBatch} label="Batch (many scripts → zip)" />
            <span className="text-xs text-mute">{text.trim().length.toLocaleString()} characters</span>
            {draft.canRestore && (
              <button type="button" onClick={draft.restore} className="min-h-11 rounded-lg border border-line px-3 text-xs text-accent hover:border-accent sm:min-h-8">
                Restore saved draft ({new Date(draft.saved!.savedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })})
              </button>
            )}
          </div>
          <div className="mt-4 space-y-3">
            <Progress frac={job.frac || zip.frac} desc={job.desc || zip.desc} running={job.running || zip.running}
              onCancel={job.running ? job.cancel : zip.cancel} cancelling={job.cancelling || zip.cancelling} />
            <ErrorBox message={job.error ?? zip.error ?? retake.error} />
          </div>
        </Card>

        <Card title="Quality & delivery">
          <div className="space-y-4">
            <Field label="Quality" hint="Max tries 5 takes per sentence and keeps the best">
              <Select value={s.quality} onChange={e => set({ quality: e.target.value })}>
                {status?.quality.map(q => <option key={q} value={q.split(" ")[0]}>{q}</option>)}
              </Select>
            </Field>
            <Field label="Style">
              <Select value={s.style} onChange={e => set({ style: e.target.value })}>
                {status && Object.keys(status.styles).map(k => <option key={k}>{k}</option>)}
              </Select>
            </Field>
            <Slider label="Speed" value={s.speed} min={0.7} max={1.3} step={0.05} onChange={v => set({ speed: v })} />
            <Slider label="Pauses" value={s.pause} min={0.4} max={2} step={0.1} onChange={v => set({ pause: v })} />
            <Toggle checked={s.denoise} onChange={v => set({ denoise: v })} label="Clean the reference" />
          </div>
        </Card>
      </div>

      {zip.result && (
        <Card title="Batch ready">
          <a className="text-accent underline" href={asset(zip.result.zip)}>Download zip</a>
          <pre className="mt-3 whitespace-pre-wrap text-xs text-mute">{zip.result.summary}</pre>
        </Card>
      )}

      {result && (
        <Card title="Result" hint="🟢 strong · 🟡 fair · 🔴 weak. Pick a part to hear it and re-record just that sentence.">
          <Waveform key={`${result.stamp}-${rev}`} src={asset(`${result.files.wav ?? ""}?v=${rev}`)} parts={result.parts} selected={sel} onSelect={setSel} />
          <div className="mt-3 flex flex-wrap gap-4 text-sm">
            {Object.entries(result.files).map(([k, u]) => <a key={k} href={asset(u)} className="text-accent underline" download>{k.toUpperCase()}</a>)}
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <ExportMenu stamp={result.stamp} hasSrt={!!result.files.srt} />
          </div>
          <details onToggle={e => setFx(e.currentTarget.open)} className="mt-4 rounded-lg border border-line">
            <summary className="flex min-h-11 cursor-pointer items-center px-3 text-sm font-medium sm:min-h-10">Effects</summary>
            <div className="border-t border-line p-3 sm:p-4">{fx && <EffectsPanel key={result.stamp} stamp={result.stamp} />}</div>
          </details>
          <ul className="mt-5 divide-y divide-line rounded-lg border border-line">
            {result.parts.map(p => (
              <li key={p.index}>
                <button onClick={() => setSel(p.index)} aria-pressed={sel === p.index}
                  className={cx("flex w-full items-start gap-3 px-3 py-2.5 text-left transition", sel === p.index ? "bg-raise" : "hover:bg-raise/50")}>
                  <span title={BADGE[p.badge]} className="mt-1 text-base">{p.badge}</span>
                  <span className="flex-1">
                    <span dir={urdu ? "rtl" : "ltr"} className={cx("block", urdu && "urdu text-base")}>{p.text}</span>
                    {p.badge !== "🟢" && p.heard && (
                      <span className="mt-0.5 flex items-baseline gap-2 text-xs text-mute" data-testid="heard">
                        <span className="shrink-0">The judge heard:</span>
                        <span dir={urdu ? "rtl" : "ltr"} className={cx("min-w-0 flex-1", urdu && "urdu !text-sm")}>{p.heard}</span>
                      </span>
                    )}
                    <span className="text-[11px] text-mute">
                      #{p.index} · {p.err != null ? `word error ${(p.err * 100).toFixed(0)}%` : "not scored"}{p.sim != null && ` · voice match ${(p.sim * 100).toFixed(0)}%`} · {p.model.split("/").pop()}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {part && (
            <div className="mt-4 space-y-3">
              <audio key={`${sel}-${rev}`} controls className="w-full" src={asset(`/api/session/parts/${sel}/audio?v=${rev}`)} />
              <textarea value={fix} onChange={e => setFix(e.target.value)} dir={urdu ? "rtl" : "ltr"} rows={2}
                className={cx("w-full rounded-lg border border-line bg-raise p-3", urdu && "urdu")} />
              <div className="flex items-center gap-3">
                <Button variant="ghost" onClick={doRetake} disabled={busy}>Re-record part {sel}</Button>
                <Progress frac={retake.frac} desc={retake.desc} running={retake.running} onCancel={retake.cancel} cancelling={retake.cancelling} />
              </div>
            </div>
          )}
        </Card>
      )}
      {!result && !busy && <button onClick={() => void refresh()} className="min-h-11 text-xs text-mute underline sm:min-h-0">Refresh voices and models</button>}
    </>
  );
}
