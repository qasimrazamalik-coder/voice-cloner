"use client";
import { useEffect, useRef, useState } from "react";
import { RenderResult, send } from "@/lib/api";
import { useAsset } from "@/lib/useAsset";
import { AiNotice, AssetAudio, AssetLink } from "@/components/Asset";
import { takeHandoff, useDraft } from "@/lib/draft";
import EffectsPanel from "@/components/EffectsPanel";
import ExportMenu from "@/components/ExportMenu";
import MicButton from "@/components/MicButton";
import Waveform from "@/components/Waveform";
import { advancedBody, renderBody, useApp } from "@/lib/store";
import { show, useT } from "@/lib/i18n";
import AdvancedPanel from "@/components/AdvancedPanel";
import { useJob } from "@/lib/useJob";
import VoiceBar from "@/components/VoiceBar";
import { Button, Card, ErrorBox, Field, Progress, Select, Slider, Toggle, cx } from "@/components/ui";

export default function Studio() {
  const { status, s, set, refresh } = useApp();
  const { t } = useT(); const x = t.studio;
  const [text, setText] = useState("");
  const [batch, setBatch] = useState(false);
  const job = useJob<RenderResult>();
  const retake = useJob<RenderResult>();
  const zip = useJob<{ zip: string; summary: string }>();
  const [sel, setSel] = useState(1);
  const [fix, setFix] = useState("");
  const [rev, setRev] = useState(0);
  const result = retake.result ?? job.result;
  const waveSrc = useAsset(result ? `${result.files.wav ?? ""}?v=${rev}` : null);
  const busy = job.running || retake.running || zip.running;
  const urdu = s.language === "Urdu";
  const draft = useDraft(text, setText);
  const scriptBox = useRef<HTMLTextAreaElement>(null);
  const [fx, setFx] = useState(false);
  // Text sent from Captures arrives through the saved draft; fill the script with it once.
  useEffect(() => { if (takeHandoff()) { try { const d = JSON.parse(localStorage.getItem("voice-cloner.draft.v1") ?? "null"); if (d?.text) setText(d.text); } catch { /* ignore */ } } }, []);
  const ready = !!status && !!s.voice && text.trim().length > 0;

  const render = () => {
    const advanced = advancedBody(s, status);
    if (batch) void zip.start(() => send("/api/batch", { ...renderBody(s, status), scripts: text, ...(advanced && { advanced }) }));
    else void job.start(() => send("/api/generate", { ...renderBody(s, status), text, ...(advanced && { advanced }) })).then(() => { setSel(1); retake.reset(); });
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
        <Card title={x.script} hint={batch ? x.scriptHintBatch : x.scriptHint}>
          <textarea ref={scriptBox} value={text} onChange={e => setText(e.target.value)} dir={urdu ? "rtl" : "ltr"} rows={10} aria-label={x.script}
            placeholder={urdu ? x.placeholderUr : x.placeholderEn}
            className={cx("w-full resize-y rounded-lg border border-line bg-raise p-3 text-text placeholder:text-mute/60", urdu && "urdu")} />
          <MicButton className="mt-3" target={scriptBox} value={text} onChange={setText} language={s.language} label={x.dictate} />
          <div className="mt-4 flex flex-wrap items-center gap-4">
            <Button onClick={render} disabled={!ready || busy}>{busy ? x.rendering : batch ? x.renderBatch : x.render}</Button>
            <Toggle checked={batch} onChange={setBatch} label={x.batch} />
            <span className="text-xs text-mute">{x.characters(text.trim().length.toLocaleString())}</span>
            {draft.canRestore && (
              <button type="button" onClick={draft.restore} className="min-h-11 rounded-lg border border-line px-3 text-xs text-accent hover:border-accent sm:min-h-8">
                {x.restore(new Date(draft.saved!.savedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }))}
              </button>
            )}
          </div>
          <div className="mt-4 space-y-3">
            <Progress frac={job.frac || zip.frac} desc={job.desc || zip.desc} running={job.running || zip.running}
              onCancel={job.running ? job.cancel : zip.cancel} cancelling={job.cancelling || zip.cancelling} />
            <ErrorBox message={job.error ?? zip.error ?? retake.error} />
          </div>
        </Card>

        <Card title={x.qualityCard}>
          <div className="space-y-4">
            <Field label={x.quality} hint={x.qualityHint}>
              <Select value={s.quality} onChange={e => set({ quality: e.target.value })}>
                {status?.quality.map(q => <option key={q} value={q.split(" ")[0]}>{show(t.quality, q)}</option>)}
              </Select>
            </Field>
            <Field label={x.style}>
              <Select value={s.style} onChange={e => set({ style: e.target.value })}>
                {status && Object.keys(status.styles).map(k => <option key={k} value={k}>{show(t.styles, k)}</option>)}
              </Select>
            </Field>
            <Slider label={x.speed} value={s.speed} min={0.7} max={1.3} step={0.05} onChange={v => set({ speed: v })} />
            <Slider label={x.pauses} value={s.pause} min={0.4} max={2} step={0.1} onChange={v => set({ pause: v })} />
            <Toggle checked={s.denoise} onChange={v => set({ denoise: v })} label={x.cleanRef} />
          </div>
        </Card>
      </div>
      <AdvancedPanel />

      {zip.result && (
        <Card title={x.batchReady}>
          <AssetLink className="text-accent underline" path={zip.result.zip}>{x.downloadZip}</AssetLink>
          <AiNotice className="mt-1" />
          <pre className="mt-3 whitespace-pre-wrap text-xs text-mute">{zip.result.summary}</pre>
        </Card>
      )}

      {result && (
        <Card title={x.result} hint={x.resultHint}>
          <Waveform key={`${result.stamp}-${rev}`} src={waveSrc} parts={result.parts} selected={sel} onSelect={setSel} />
          <div className="mt-3 flex flex-wrap gap-4 text-sm">
            {Object.entries(result.files).map(([k, u]) => <AssetLink key={k} path={u} className="text-accent underline" download>{k.toUpperCase()}</AssetLink>)}
          </div>
          <AiNotice className="mt-2" />
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <ExportMenu stamp={result.stamp} hasSrt={!!result.files.srt} />
          </div>
          <details onToggle={e => setFx(e.currentTarget.open)} className="mt-4 rounded-lg border border-line">
            <summary className="flex min-h-11 cursor-pointer items-center px-3 text-sm font-medium sm:min-h-10">{x.effects}</summary>
            <div className="border-t border-line p-3 sm:p-4">{fx && <EffectsPanel key={result.stamp} stamp={result.stamp} />}</div>
          </details>
          <ul className="mt-5 divide-y divide-line rounded-lg border border-line">
            {result.parts.map(p => (
              <li key={p.index}>
                <button onClick={() => setSel(p.index)} aria-pressed={sel === p.index}
                  className={cx("flex w-full items-start gap-3 px-3 py-2.5 text-start transition", sel === p.index ? "bg-raise" : "hover:bg-raise/50")}>
                  <span title={t.badge[p.badge]} className="mt-1 text-base">{p.badge}</span>
                  <span className="flex-1">
                    <span dir={urdu ? "rtl" : "ltr"} className={cx("block", urdu && "urdu text-base")}>{p.text}</span>
                    {p.badge !== "🟢" && p.heard && (
                      <span className="mt-0.5 flex items-baseline gap-2 text-xs text-mute" data-testid="heard">
                        <span className="shrink-0">{x.judgeHeard}</span>
                        <span dir={urdu ? "rtl" : "ltr"} className={cx("min-w-0 flex-1", urdu && "urdu !text-sm")}>{p.heard}</span>
                      </span>
                    )}
                    <span className="text-[11px] text-mute">
                      #{p.index} · {p.err != null ? x.wordError((p.err * 100).toFixed(0)) : x.notScored}{p.sim != null && x.voiceMatch((p.sim * 100).toFixed(0))} · <bdi>{p.model.split("/").pop()}</bdi>
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {part && (
            <div className="mt-4 space-y-3">
              <AssetAudio key={`${sel}-${rev}`} controls className="w-full" path={`/api/session/parts/${sel}/audio?v=${rev}`} />
              <textarea value={fix} onChange={e => setFix(e.target.value)} dir={urdu ? "rtl" : "ltr"} rows={2}
                className={cx("w-full rounded-lg border border-line bg-raise p-3", urdu && "urdu")} />
              <div className="flex items-center gap-3">
                <Button variant="ghost" onClick={doRetake} disabled={busy}>{x.rerecord(sel)}</Button>
                <Progress frac={retake.frac} desc={retake.desc} running={retake.running} onCancel={retake.cancel} cancelling={retake.cancelling} />
              </div>
            </div>
          )}
        </Card>
      )}
      {!result && !busy && <button onClick={() => void refresh()} className="min-h-11 text-xs text-mute underline sm:min-h-0">{x.refresh}</button>}
    </>
  );
}
