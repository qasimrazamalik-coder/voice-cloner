"use client";
import { useEffect, useRef, useState } from "react";
import { asset, Part, RenderResult, send } from "@/lib/api";
import { renderBody, useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import VoiceBar from "@/components/VoiceBar";
import { BADGE, Button, Card, ErrorBox, Field, Progress, Select, cx } from "@/components/ui";

type Cfg = { model: string; adapter: string };

const mean = (xs: (number | null)[]) => { const v = xs.filter((x): x is number => x != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
const pct = (x: number | null) => (x == null ? "—" : `${(x * 100).toFixed(0)}%`);

function Summary({ parts }: { parts: Part[] }) {
  const sim = mean(parts.map(p => p.sim)), err = mean(parts.map(p => p.err));
  const red = parts.filter(p => p.badge === "🔴").length;
  return (
    <dl className="grid grid-cols-3 gap-2 text-center text-xs" data-testid="summary">
      <div className="rounded-lg bg-raise p-2"><dt className="text-mute">Voice match</dt><dd className="mt-0.5 text-base font-semibold">{pct(sim)}</dd></div>
      <div className="rounded-lg bg-raise p-2"><dt className="text-mute">Word error</dt><dd className="mt-0.5 text-base font-semibold">{pct(err)}</dd></div>
      <div className="rounded-lg bg-raise p-2"><dt className="text-mute">Weak parts</dt><dd className={cx("mt-0.5 text-base font-semibold", red > 0 && "text-bad")}>{red}</dd></div>
    </dl>
  );
}

function Side({ title, cfg, setCfg, job, urdu, models, adapters, base, auto }: {
  title: string; cfg: Cfg; setCfg: (c: Cfg) => void; job: ReturnType<typeof useJob<RenderResult>>; urdu: boolean;
  models: string[]; adapters: string[]; base: string; auto: string;
}) {
  const r = job.result;
  return (
    <Card title={title} className="min-w-0">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Speech model"><Select value={cfg.model} onChange={e => setCfg({ ...cfg, model: e.target.value })}><option value={auto}>{auto}</option>{models.map(m => <option key={m}>{m}</option>)}</Select></Field>
        <Field label="Adapter"><Select value={cfg.adapter} onChange={e => setCfg({ ...cfg, adapter: e.target.value })}><option value={base}>{base}</option>{adapters.map(a => <option key={a}>{a}</option>)}</Select></Field>
      </div>
      <div className="mt-4 space-y-3">
        <Progress frac={job.frac} desc={job.desc} running={job.running} onCancel={job.cancel} cancelling={job.cancelling} />
        <ErrorBox message={job.error} />
        {r && (
          <>
            <audio controls className="w-full" src={asset(r.files.wav ?? "")} aria-label={`${title} audio`} />
            <Summary parts={r.parts} />
            <ul className="divide-y divide-line rounded-lg border border-line">
              {r.parts.map(p => (
                <li key={p.index} className="flex gap-2 px-3 py-2">
                  <span title={BADGE[p.badge]}>{p.badge}</span>
                  <span className="min-w-0 flex-1">
                    <span dir={urdu ? "rtl" : "ltr"} className={cx("block", urdu && "urdu text-base")}>{p.text}</span>
                    <span className="text-[11px] text-mute">{p.err != null ? `error ${pct(p.err)}` : "not scored"} · match {pct(p.sim)} · {p.model.split("/").pop()}</span>
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Card>
  );
}

export default function Compare() {
  const { status, s } = useApp();
  const [text, setText] = useState("");
  const [a, setA] = useState<Cfg>({ model: "", adapter: "" });
  const [b, setB] = useState<Cfg>({ model: "", adapter: "" });
  const ja = useJob<RenderResult>(), jb = useJob<RenderResult>();
  const queued = useRef(false);
  const urdu = s.language === "Urdu";

  useEffect(() => {
    if (!status) return;
    setA(c => ({ model: c.model || status.auto, adapter: c.adapter || status.base_adapter }));
    setB(c => ({ model: c.model || status.auto, adapter: c.adapter || status.adapters[0] || status.base_adapter }));
  }, [status]);

  // B starts after A finishes so the single GPU worker never holds two jobs of this page at once.
  useEffect(() => {
    if (queued.current && !ja.running && (ja.result || ja.error)) {
      queued.current = false;
      void jb.start(() => send("/api/generate", { ...renderBody(s, status), text, model: b.model, adapter: b.adapter }));
    }
  }, [ja.running, ja.result, ja.error, jb, s, status, text, b]);

  const run = () => {
    queued.current = true; jb.reset();
    void ja.start(() => send("/api/generate", { ...renderBody(s, status), text, model: a.model, adapter: a.adapter }));
  };
  const busy = ja.running || jb.running;
  const modelNames = status?.models.map(m => m.label) ?? [];

  return (
    <>
      <VoiceBar />
      <Card title="Same text, two setups" hint="Renders the text once with each setup, then lines up the judges’ scores. Use it to see whether an adapter or a fallback model actually helps your voice.">
        <textarea value={text} onChange={e => setText(e.target.value)} dir={urdu ? "rtl" : "ltr"} rows={5} aria-label="Text to compare"
          placeholder={urdu ? "ایک دو جملے لکھیں…" : "Write a few sentences…"}
          className={cx("w-full resize-y rounded-lg border border-line bg-raise p-3 placeholder:text-mute/60", urdu && "urdu")} />
        <div className="mt-4 flex items-center gap-4">
          <Button onClick={run} disabled={busy || !text.trim() || !s.voice}>{busy ? "Rendering…" : "Compare"}</Button>
          <span className="text-xs text-mute">Uses the voice, language and quality chosen above and in the Studio.</span>
        </div>
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Side title="A" cfg={a} setCfg={setA} job={ja} urdu={urdu} models={modelNames} adapters={status?.adapters ?? []} base={status?.base_adapter ?? ""} auto={status?.auto ?? ""} />
        <Side title="B" cfg={b} setCfg={setB} job={jb} urdu={urdu} models={modelNames} adapters={status?.adapters ?? []} base={status?.base_adapter ?? ""} auto={status?.auto ?? ""} />
      </div>
    </>
  );
}
