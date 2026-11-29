"use client";
import { useEffect, useState } from "react";
import { Clip, get, send, upload } from "@/lib/api";
import { useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import { Button, Card, ErrorBox, Field, Input, Progress, Select, Slider, Toggle } from "@/components/ui";

type Prep = { summary: string; clips: Clip[]; name: string };

function Loss({ points }: { points: number[][] }) {
  if (points.length < 2) return null;
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const d = points.map((p, i) => `${i ? "L" : "M"}${((p[0] - x0) / (x1 - x0 || 1)) * 300},${58 - ((p[1] - y0) / (y1 - y0 || 1)) * 52}`).join(" ");
  return (
    <figure>
      <svg viewBox="0 0 300 60" className="h-24 w-full rounded-lg border border-line bg-raise" role="img" aria-label="Training loss over steps">
        <path d={d} fill="none" stroke="var(--color-accent)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className="mt-1 text-[11px] text-mute">Loss {y1.toFixed(3)} → {ys[ys.length - 1].toFixed(3)} over {x1} steps. Falling is good; flat-lining means more data helps more than more steps.</figcaption>
    </figure>
  );
}

export default function Train() {
  const { status, s, set, refresh } = useApp();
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
  const prep = useJob<Prep>();
  const train = useJob<{ message: string }>();
  const evalJob = useJob<{ markdown: string; adapters: string[] }>();

  useEffect(() => { if (prep.result) { setClips(prep.result.clips); setSummary(prep.result.summary); setDsName(prep.result.name); void refresh(); } }, [prep.result, refresh]);
  useEffect(() => { if (train.result || evalJob.result) void refresh(); }, [train.result, evalJob.result, refresh]);

  const loadDs = async (n: string) => {
    setDsName(n); setMsg(null);
    if (!n) { setClips([]); setSummary(""); return; }
    const r = await get<{ summary: string; clips: Clip[] }>(`/api/datasets/${encodeURIComponent(n)}/clips`);
    setClips(r.clips); setSummary(r.summary);
  };
  const prepare = () => {
    const f = new FormData(); f.append("name", name); f.append("language", lang); f.append("denoise", String(s.denoise));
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
      <Card title="1 · Prepare your recordings" hint="15+ minutes of clean speech from one person gives a real improvement. Long files are cut automatically and transcribed.">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Voice name"><Input value={name} onChange={e => setName(e.target.value)} placeholder="ali-narrator" /></Field>
          <Field label="Language"><Select value={lang} onChange={e => setLang(e.target.value)}>{(status?.languages ?? []).map(l => <option key={l}>{l}</option>)}</Select></Field>
          <Field label="Recordings"><input type="file" multiple accept="audio/*,video/*" onChange={e => setFiles([...(e.target.files ?? [])])} className="block w-full text-sm text-mute file:mr-3 file:rounded-lg file:border-0 file:bg-raise file:px-3 file:py-2 file:text-text" /></Field>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <Button onClick={prepare} disabled={!name.trim() || !files.length || prep.running}>{prep.running ? "Preparing…" : `Cut & transcribe ${files.length || ""}`}</Button>
          <Toggle checked={s.denoise} onChange={v => set({ denoise: v })} label="Clean noise" />
          <Field label=""><Select value={dsName} onChange={e => void loadDs(e.target.value)}><option value="">Open an existing dataset…</option>{status?.datasets.map(d => <option key={d}>{d}</option>)}</Select></Field>
        </div>
        <div className="mt-3 space-y-2">
          <Progress frac={prep.frac} desc={prep.log.split("\n").pop() ?? ""} running={prep.running} />
          <ErrorBox message={prep.error} />
        </div>
      </Card>

      {clips.length > 0 && (
        <Card title="2 · Check the transcripts" hint="Wrong text teaches the model wrong sounds. Fix errors; clear a line to drop that clip.">
          <p className="mb-3 text-sm text-mute">{clips.length} clips · {minutes.toFixed(1)} min {summary.includes("under 10") && <span className="text-warn">· under 10 min — add more recordings for a real gain</span>}</p>
          <div className="max-h-96 space-y-2 overflow-y-auto pr-1">
            {clips.map((c, i) => (
              <div key={c.id} className="flex items-start gap-3">
                <span className="mt-2 w-14 shrink-0 text-[11px] text-mute">{c.sec.toFixed(1)}s</span>
                <textarea value={c.text} rows={2} dir="auto" onChange={e => setClips(cs => cs.map((x, j) => j === i ? { ...x, text: e.target.value } : x))}
                  className="urdu w-full rounded-lg border border-line bg-raise p-2 text-sm" aria-label={`Transcript ${c.id}`} />
              </div>
            ))}
          </div>
          <div className="mt-4 flex items-center gap-3"><Button variant="ghost" onClick={() => void saveFixes()}>Save fixes</Button>{msg && <span className="text-sm text-accent">{msg}</span>}</div>
        </Card>
      )}

      <Card title="3 · Fine-tune" hint="LoRA adapters are small files. Checkpoints are saved as it goes; stop any time and keep what exists.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Slider label="Steps" value={steps} min={200} max={6000} step={100} onChange={setSteps} />
          <Slider label="LoRA rank" value={rank} min={8} max={64} step={8} onChange={setRank} />
          <Field label="Learning rate"><Select value={lr} onChange={e => setLr(Number(e.target.value))}>{[5e-5, 1e-4, 2e-4].map(v => <option key={v} value={v}>{v}</option>)}</Select></Field>
          <Field label="Adapt"><Select value={targets} onChange={e => setTargets(e.target.value)}><option>Attention + MLP (stronger)</option><option>Attention only (lighter)</option></Select></Field>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <Button disabled={!dsName || train.running} onClick={() => void train.start(() => send("/api/train", { name: dsName, steps, lora_r: rank, lora_alpha: rank * 2, lr, targets, resume }))}>
            {train.running ? "Training…" : `Train on “${dsName || "…"}”`}
          </Button>
          <Button variant="danger" disabled={!train.running} onClick={() => void send("/api/train/stop")}>Stop</Button>
          <Toggle checked={resume} onChange={setResume} label="Resume from last checkpoint" />
        </div>
        <div className="mt-4 space-y-3">
          <Progress frac={train.frac} desc={train.desc} running={train.running} />
          <Loss points={train.train?.points ?? []} />
          {train.log && <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-raise p-3 text-[11px] text-mute">{train.log}</pre>}
          <ErrorBox message={train.error} />
        </div>
      </Card>

      <Card title="4 · Pick the best checkpoint" hint="Renders held-out sentences with each saved checkpoint, scores voice match and word errors, and keeps the winner.">
        <div className="flex flex-wrap items-center gap-4">
          <Button variant="ghost" disabled={!dsName || evalJob.running} onClick={() => void evalJob.start(() => send("/api/train/evaluate", { name: dsName, n_sentences: 4 }))}>{evalJob.running ? "Comparing…" : "Compare checkpoints"}</Button>
          <span className="text-xs text-mute">Uses the GPU; wait for training to finish first.</span>
        </div>
        <div className="mt-3 space-y-2"><ErrorBox message={evalJob.error} /></div>
        {(evalJob.markdown || evalJob.result?.markdown) && <pre className="mt-3 overflow-x-auto whitespace-pre text-xs">{evalJob.result?.markdown ?? evalJob.markdown}</pre>}
      </Card>
    </>
  );
}
