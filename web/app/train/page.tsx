"use client";
import { useEffect, useState } from "react";
import { AdapterInfo, Clip, ClipFlags, Estimate, get, send, upload } from "@/lib/api";
import { AssetLink } from "@/components/Asset";
import { Consent } from "@/components/controls";
import { useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import { show, useT } from "@/lib/i18n";
import { Button, Card, ErrorBox, Field, Input, Progress, Select, Slider, Toggle } from "@/components/ui";

type Prep = { summary: string; clips: Clip[]; name: string };

function Loss({ points }: { points: number[][] }) {
  const { t } = useT();
  if (points.length < 2) return null;
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const d = points.map((p, i) => `${i ? "L" : "M"}${((p[0] - x0) / (x1 - x0 || 1)) * 300},${58 - ((p[1] - y0) / (y1 - y0 || 1)) * 52}`).join(" ");
  return (
    <figure>
      <svg viewBox="0 0 300 60" className="h-24 w-full rounded-lg border border-line bg-raise" role="img" aria-label={t.train.lossAria}>
        <path d={d} fill="none" stroke="var(--color-accent)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className="mt-1 text-[11px] text-mute">{t.train.loss(y1.toFixed(3), ys[ys.length - 1].toFixed(3), x1)}</figcaption>
    </figure>
  );
}

export default function Train() {
  const { status, s, set, refresh } = useApp();
  const { t } = useT(); const x = t.train;
  const [name, setName] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [lang, setLang] = useState("Urdu");
  const [clips, setClips] = useState<Clip[]>([]);
  const [summary, setSummary] = useState("");
  const [dsName, setDsName] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [steps, setSteps] = useState(1500);
  const [rank, setRank] = useState(32);
  const [lr, setLr] = useState(1e-4);
  const [targets, setTargets] = useState("Attention + MLP (stronger)");
  const [resume, setResume] = useState(false);
  // Advanced training settings. Defaults mirror the API's TrainBody; alpha follows rank × 2 until the user sets it.
  const [alpha, setAlpha] = useState<number | null>(null);
  const [dropout, setDropout] = useState(0.05);
  const [batchTokens, setBatchTokens] = useState(4096);
  const [gradAcc, setGradAcc] = useState(2);
  const [warmup, setWarmup] = useState(0.02);
  const [saveEveryRaw, setSaveEveryRaw] = useState("250");
  const saveEvery = Math.max(50, Math.round(Number(saveEveryRaw) || 250));
  const prep = useJob<Prep>();
  const [patience, setPatience] = useState(0);
  const [flags, setFlags] = useState<ClipFlags | null>(null);
  const [est, setEst] = useState<Estimate | null>(null);
  const [adapter, setAdapter] = useState<AdapterInfo | null>(null);
  const [adMsg, setAdMsg] = useState<string | null>(null);
  const train = useJob<{ message: string }>();
  const evalJob = useJob<{ markdown: string; adapters: string[] }>();

  useEffect(() => { if (prep.result) { setClips(prep.result.clips); setSummary(prep.result.summary); setDsName(prep.result.name); void refresh(); } }, [prep.result, refresh]);
  useEffect(() => { if (train.result || evalJob.result) void refresh(); }, [train.result, evalJob.result, refresh]);

  useEffect(() => {
    if (!dsName) { setFlags(null); setEst(null); return; }
    get<ClipFlags>(`/api/datasets/${encodeURIComponent(dsName)}/flags`).then(setFlags).catch(() => setFlags(null));
  }, [dsName, clips.length, msg]);
  useEffect(() => {
    if (!dsName) return;
    const q = new URLSearchParams({ name: dsName, steps: String(steps) });
    get<Estimate>(`/api/train/estimate?${q}`).then(setEst).catch(() => setEst(null));
  }, [dsName, steps, clips.length, train.running]);
  const flagged = new Set(flags?.clips.map(c => c.id));
  const reasonsOf = (id: string) => flags?.clips.find(c => c.id === id)?.reasons ?? [];
  const showAdapter = async (n: string) => {
    setAdMsg(null);
    if (!n) { setAdapter(null); return; }
    try { setAdapter(await get<AdapterInfo>(`/api/adapters/${encodeURIComponent(n)}`)); } catch (e) { setAdMsg(e instanceof Error ? e.message : String(e)); }
  };
  const deleteAdapter = async () => {
    if (!adapter || !window.confirm(x.confirmDel(adapter.name))) return;
    try { setAdMsg((await send<{ message: string }>(`/api/adapters/${encodeURIComponent(adapter.name)}`, undefined, "DELETE")).message); setAdapter(null); void refresh(); }
    catch (e) { setAdMsg(e instanceof Error ? e.message : String(e)); }
  };

  const loadDs = async (n: string) => {
    setDsName(n); setMsg(null);
    if (!n) { setClips([]); setSummary(""); return; }
    const r = await get<{ summary: string; clips: Clip[] }>(`/api/datasets/${encodeURIComponent(n)}/clips`);
    setClips(r.clips); setSummary(r.summary);
  };
  const [consent, setConsent] = useState(false);
  const prepare = () => {
    if (!consent) return;
    const f = new FormData(); f.append("name", name); f.append("language", lang); f.append("denoise", String(s.denoise)); f.append("consent", "true");
    files.forEach(x => f.append("files", x));
    void prep.start(() => upload("/api/datasets/prepare", f));
  };
  const saveFixes = async () => {
    try { setMsg((await send<{ message: string }>(`/api/datasets/${encodeURIComponent(dsName)}/clips`, clips.map(c => ({ id: c.id, text: c.text })), "PUT")).message); }
    catch (e) { setMsg(e instanceof Error ? e.message : String(e)); }
  };
  const minutes = clips.reduce((a, c) => a + c.sec, 0) / 60;

  return (
    <>
      <Card title={x.prep} hint={x.prepHint}>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label={x.voiceName}><Input value={name} onChange={e => setName(e.target.value)} placeholder="ali-narrator" dir="auto" /></Field>
          <Field label={x.language}><Select value={lang} onChange={e => setLang(e.target.value)}>{(status?.languages ?? []).map(l => <option key={l} value={l}>{show(t.lang, l)}</option>)}</Select></Field>
          <Field label={x.recordings}><input type="file" multiple accept="audio/*,video/*" onChange={e => setFiles([...(e.target.files ?? [])])} className="block w-full text-sm text-mute file:me-3 file:rounded-lg file:border-0 file:bg-raise file:px-3 file:py-2 file:text-text" /></Field>
        </div>
        <div className="mt-4"><Consent checked={consent} onChange={setConsent} /></div>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <Button onClick={prepare} disabled={!name.trim() || !files.length || !consent || prep.running}>{prep.running ? x.preparing : x.cut(files.length ? String(files.length) : "")}</Button>
          <Toggle checked={s.denoise} onChange={v => set({ denoise: v })} label={x.cleanNoise} />
          <Field label=""><Select value={dsName} onChange={e => void loadDs(e.target.value)}><option value="">{x.openDs}</option>{status?.datasets.map(d => <option key={d}>{d}</option>)}</Select></Field>
        </div>
        <div className="mt-3 space-y-2">
          <Progress frac={prep.frac} desc={prep.log.split("\n").pop() ?? ""} running={prep.running} onCancel={prep.cancel} cancelling={prep.cancelling} />
          <ErrorBox message={prep.error} />
        </div>
      </Card>

      {clips.length > 0 && (
        <Card title={x.check} hint={x.checkHint}>
          <p className="mb-3 text-sm text-mute">{x.clipsMin(clips.length, minutes.toFixed(1))}{summary.includes("under 10") && <span className="text-warn">{x.under10}</span>}
            {flags && flags.flagged > 0 && <span className="text-warn">{x.flagged(flags.flagged)}</span>}</p>
          <div className="max-h-96 space-y-2 overflow-y-auto pe-1">
            {clips.map((c, i) => (
              <div key={c.id} className={flagged.has(c.id) ? "rounded-lg border border-warn/40 p-1.5" : "p-1.5"}>
               <div className="flex items-start gap-3">
                <span className="mt-2 w-14 shrink-0 text-[11px] text-mute">{c.sec.toFixed(1)}s</span>
                <textarea value={c.text} rows={2} dir="auto" onChange={e => setClips(cs => cs.map((x, j) => j === i ? { ...x, text: e.target.value } : x))}
                  className="urdu w-full rounded-lg border border-line bg-raise p-2 text-sm" aria-label={x.transcript(c.id)} />
               </div>
               {flagged.has(c.id) && <p className="mt-1 ps-[68px] text-[11px] text-warn">⚠ {reasonsOf(c.id).join(" · ")}</p>}
              </div>
            ))}
          </div>
          <div className="mt-4 flex items-center gap-3"><Button variant="ghost" onClick={() => void saveFixes()}>{x.saveFixes}</Button>{msg && <span className="text-sm text-accent">{msg}</span>}</div>
        </Card>
      )}

      <Card title={x.tune} hint={x.tuneHint}>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Slider label={x.steps} value={steps} min={200} max={6000} step={100} onChange={setSteps} />
          <Slider label={x.rank} value={rank} min={8} max={64} step={8} onChange={setRank} />
          <Field label={x.lr}><Select value={lr} onChange={e => setLr(Number(e.target.value))}>{[5e-5, 1e-4, 2e-4].map(v => <option key={v} value={v}>{v}</option>)}</Select></Field>
          <Field label={x.adapt}><Select value={targets} onChange={e => setTargets(e.target.value)}><option value="Attention + MLP (stronger)">{x.targetsStrong}</option><option value="Attention only (lighter)">{x.targetsLight}</option></Select></Field>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <Button disabled={!dsName || train.running} onClick={() => void train.start(() => send("/api/train", {
            name: dsName, steps, lora_r: rank, lora_alpha: alpha ?? rank * 2, lora_dropout: dropout, lr, targets,
            batch_tokens: batchTokens, grad_acc: gradAcc, warmup, save_every: saveEvery, resume, patience,
          }))}>
            {train.running ? x.training : x.trainOn(dsName || "…")}
          </Button>
          <Button variant="danger" disabled={!train.running} onClick={() => void send("/api/train/stop")}>{x.stop}</Button>
          <Toggle checked={resume} onChange={setResume} label={x.resume} />
          <Field label={x.stopEarly}><Select value={patience} onChange={e => setPatience(Number(e.target.value))}><option value={0}>{x.never}</option><option value={3}>{x.checks(3)}</option><option value={5}>{x.checks(5)}</option></Select></Field>
        </div>
        <details className="mt-4 rounded-lg border border-line" data-testid="train-advanced">
          <summary className="flex min-h-11 cursor-pointer items-center justify-between gap-3 px-3 text-sm font-medium sm:min-h-10">
            <span>{x.advTitle}</span>
            <span className="text-xs font-normal text-mute">{x.advSub}</span>
          </summary>
          <div className="grid gap-5 border-t border-line p-3 sm:grid-cols-2 sm:p-4 lg:grid-cols-3">
            <div>
              <Field label={x.alpha(alpha ?? rank * 2, alpha == null)}>
                <input type="range" min={4} max={256} step={4} value={alpha ?? rank * 2} onChange={e => setAlpha(Number(e.target.value))} className="w-full accent-[var(--color-accent)]" aria-label={x.alphaAria} />
              </Field>
              <p className="mt-1 text-[11px] text-mute">{x.alphaHelp}
                {alpha != null && <button type="button" onClick={() => setAlpha(null)} className="ms-2 inline-flex min-h-11 items-center text-accent underline sm:min-h-0">{x.backAuto}</button>}</p>
            </div>
            <div>
              <Slider label={x.dropout} value={dropout} min={0} max={0.3} step={0.01} onChange={setDropout} />
              <p className="mt-1 text-[11px] text-mute">{x.dropoutHelp}</p>
            </div>
            <div>
              <Field label={x.batch(batchTokens)}>
                <input type="range" min={1024} max={8192} step={512} value={batchTokens} onChange={e => setBatchTokens(Number(e.target.value))} className="w-full accent-[var(--color-accent)]" aria-label={x.batchAria} />
              </Field>
              <p className="mt-1 text-[11px] text-mute">{x.batchHelp}</p>
            </div>
            <div>
              <Field label={x.grad(gradAcc)}>
                <input type="range" min={1} max={8} step={1} value={gradAcc} onChange={e => setGradAcc(Number(e.target.value))} className="w-full accent-[var(--color-accent)]" aria-label={x.gradAria} />
              </Field>
              <p className="mt-1 text-[11px] text-mute">{x.gradHelp}</p>
            </div>
            <div>
              <Slider label={x.warmup} value={warmup} min={0} max={0.1} step={0.01} onChange={setWarmup} />
              <p className="mt-1 text-[11px] text-mute">{x.warmupHelp}</p>
            </div>
            <div>
              <Field label={x.saveEvery} hint={x.saveEveryHint}>
                <Input type="number" inputMode="numeric" min={50} step={50} value={saveEveryRaw} onChange={e => setSaveEveryRaw(e.target.value)} onBlur={() => setSaveEveryRaw(String(saveEvery))} className="min-h-11 sm:min-h-0" />
              </Field>
            </div>
            <p className="text-[11px] text-mute sm:col-span-2 lg:col-span-3">{x.adaptNote}</p>
          </div>
        </details>
        {est && (
          <div className="mt-3 space-y-1 text-xs text-mute" data-testid="estimate">
            {est.warnings.map(w => <p key={w} className="text-warn">⚠ {w}</p>)}
            <p>{est.eta_minutes != null ? x.eta(est.eta_minutes, steps, est.eta_note) : est.eta_note.charAt(0).toUpperCase() + est.eta_note.slice(1) + "."}</p>
          </div>
        )}
        <div className="mt-4 space-y-3">
          <Progress frac={train.frac} desc={train.desc} running={train.running} onCancel={train.cancel} cancelling={train.cancelling} />
          <Loss points={train.train?.points ?? []} />
          {train.log && <pre dir="ltr" className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-raise p-3 text-[11px] text-mute">{train.log}</pre>}
          <ErrorBox message={train.error} />
        </div>
      </Card>

      <Card title={x.pick} hint={x.pickHint}>
        <div className="flex flex-wrap items-center gap-4">
          <Button variant="ghost" disabled={!dsName || evalJob.running} onClick={() => void evalJob.start(() => send("/api/train/evaluate", { name: dsName, n_sentences: 4 }))}>{evalJob.running ? x.comparing : x.compare}</Button>
          <span className="text-xs text-mute">{x.gpuNote}</span>
        </div>
        <div className="mt-3 space-y-2"><ErrorBox message={evalJob.error} /></div>
        {(evalJob.markdown || evalJob.result?.markdown) && <pre dir="ltr" className="mt-3 overflow-x-auto whitespace-pre text-xs">{evalJob.result?.markdown ?? evalJob.markdown}</pre>}
      </Card>

      <Card title={x.adapters} hint={x.adaptersHint}>
        <div className="flex flex-wrap items-end gap-4">
          <Field label={x.adapter}><Select value={adapter?.name ?? ""} onChange={e => void showAdapter(e.target.value)}><option value="">{x.choose}</option>{status?.adapters.map(a => <option key={a}>{a}</option>)}</Select></Field>
          {adapter && <AssetLink path={`/api/adapters/${encodeURIComponent(adapter.name)}/zip`} download className="min-h-11 rounded-lg border border-line px-4 py-2 text-sm hover:border-mute sm:min-h-0">{x.zip}</AssetLink>}
          {adapter && <Button variant="danger" onClick={() => void deleteAdapter()}>{x.del}</Button>}
        </div>
        {adapter && (
          <dl className="mt-4 grid gap-x-6 gap-y-1 text-xs text-mute sm:grid-cols-2">
            <div><dt className="inline">{x.base}</dt><dd dir="ltr" className="inline text-text">{adapter.base_model}</dd></div>
            <div><dt className="inline">{x.exported}</dt><dd className="inline text-text">{adapter.exported ?? "—"}</dd></div>
            <div><dt className="inline">{x.size}</dt><dd dir="ltr" className="inline text-text">{adapter.size_mb} MB</dd></div>
            {adapter.training && <div><dt className="inline">{x.trained}</dt><dd className="inline text-text">{x.trainedVal(String(adapter.training.steps_done), String(adapter.training.data_minutes), !!adapter.training.stopped_early)}</dd></div>}
          </dl>
        )}
        {adMsg && <p className="mt-3 text-sm text-accent">{adMsg}</p>}
      </Card>
    </>
  );
}

