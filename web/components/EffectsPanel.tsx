"use client";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { asset, ChainStep, EffectsApplyResult, exportPath, send } from "@/lib/api";
import { useExportMeta } from "@/lib/useExportMeta";
import { ConfirmButton, SmallButton, btn, tall } from "./controls";
import ExportMenu from "./ExportMenu";
import { ErrorBox, Input, Select, cx } from "./ui";

type Step = ChainStep & { uid: number };
const nice = (t: string) => { const s = t.replace(/[_-]+/g, " "); return s.charAt(0).toUpperCase() + s.slice(1); };
const stepFor = (type: string, schema: Record<string, { default: number }> | undefined): ChainStep => ({ type, params: Object.fromEntries(Object.entries(schema ?? {}).map(([k, p]) => [k, p.default])) });
const key = (c: ChainStep[]) => JSON.stringify(c.map(s => ({ type: s.type, params: s.params })));
const stepSize = (min: number, max: number) => { const r = max - min; return r > 20 ? 1 : r > 2 ? 0.1 : 0.01; };

/** Effects for one history entry: pick a preset or build a chain, hear 8 seconds, then save it as a new version or as a preset. The original is never changed. */
export default function EffectsPanel({ stamp, onApplied }: { stamp: string; onApplied?: (r: EffectsApplyResult) => void }) {
  const { meta, error, reload } = useExportMeta(true);
  const uid = useRef(0);
  const [chain, setChain] = useState<Step[]>([]);
  const [preset, setPreset] = useState("");
  const [add, setAdd] = useState("");
  const [name, setName] = useState("");
  const [previewOn, setPreviewOn] = useState(false);
  const [previewSrc, setPreviewSrc] = useState("");
  const [busy, setBusy] = useState<"apply" | "save" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [applied, setApplied] = useState<EffectsApplyResult | null>(null);

  const types = useMemo(() => Object.keys(meta?.effects ?? {}), [meta]);
  const cur = key(chain);
  const presetObj = meta?.presets.find(p => p.name === preset);
  const edited = !!presetObj && key(presetObj.chain) !== cur;
  useEffect(() => { if (!add && types.length) setAdd(types[0]); }, [types, add]);

  // Live preview: a short pause after the last change, then the preview URL is rebuilt. The audio element reloads and plays from the start.
  useEffect(() => {
    if (!previewOn || !chain.length) { setPreviewSrc(""); return; }
    const t = setTimeout(() => setPreviewSrc(asset(exportPath(stamp, { format: "wav", sampleRate: "", normalize: false, preset: "", chain, preview: true }))), 450);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewOn, cur, stamp]);

  const load = (c: ChainStep[]) => setChain(c.map(s => ({ type: s.type, params: { ...s.params }, uid: ++uid.current })));
  const pick = (p: string) => { setNote(null); setErr(null); if (p === preset) { setPreset(""); setChain([]); return; } setPreset(p); load(meta?.presets.find(x => x.name === p)?.chain ?? []); };
  const patch = (i: number, k: string, v: number) => setChain(c => c.map((s, j) => (j === i ? { ...s, params: { ...s.params, [k]: v } } : s)));
  const move = (i: number, d: -1 | 1) => setChain(c => { const n = [...c], j = i + d; if (j < 0 || j >= n.length) return c; [n[i], n[j]] = [n[j], n[i]]; return n; });
  const strip = (): ChainStep[] => chain.map(s => ({ type: s.type, params: s.params }));

  const run = async (kind: "apply" | "save", fn: () => Promise<void>) => {
    setBusy(kind); setErr(null); setNote(null);
    try { await fn(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(null); }
  };
  const apply = () => run("apply", async () => {
    const body = preset && !edited ? { stamp, preset } : { stamp, chain: strip(), label: preset || undefined };
    const r = await send<EffectsApplyResult>("/api/effects/apply", body);
    setApplied(r); onApplied?.(r);
  });
  const saveAs = () => run("save", async () => {
    const n = name.trim();
    await send("/api/effects/presets", { name: n, chain: strip() });
    setNote(`Preset “${n}” saved.`); setName(""); reload();
  });
  const remove = () => run("save", async () => {
    await send(`/api/effects/presets/${encodeURIComponent(preset)}`, undefined, "DELETE");
    setNote(`Preset “${preset}” deleted.`); setPreset(""); reload();
  });

  if (error && !meta) return <div className="space-y-2"><ErrorBox message={`Couldn’t load effects: ${error}`} /><SmallButton onClick={reload}>Try again</SmallButton></div>;
  if (!meta) return <p role="status" className="text-sm text-mute">Loading effects…</p>;
  if (!types.length) return <p className="text-sm text-mute">This API doesn’t list any effects yet.</p>;

  return (
    <div className="space-y-5">
      <div>
        <p id={`pre-${stamp}`} className="mb-2 text-xs font-medium text-mute">Presets</p>
        <div role="group" aria-labelledby={`pre-${stamp}`} className="flex flex-wrap gap-2">
          {meta.presets.map(p => (
            <button key={p.name} type="button" aria-pressed={preset === p.name} onClick={() => pick(p.name)}
              className={cx("min-h-11 rounded-full border px-3.5 text-sm transition sm:min-h-9", preset === p.name ? "border-accent bg-accent-dim/40 text-text" : "border-line bg-raise text-mute hover:border-mute hover:text-text")}>
              {p.name}{!p.builtin && <span className="ms-1.5 text-[11px] text-accent">yours</span>}
            </button>
          ))}
        </div>
        {presetObj && !presetObj.builtin && <div className="mt-2"><ConfirmButton label={`Delete preset “${preset}”`} confirmLabel="Yes, delete preset" onConfirm={() => void remove()} disabled={busy !== null} /></div>}
      </div>

      <div>
        <p className="mb-2 text-xs font-medium text-mute">Chain{edited && <span className="ms-2 text-warn">changed from {preset}</span>}</p>
        {!chain.length && <p className="rounded-lg border border-dashed border-line px-3 py-4 text-sm text-mute">No effects yet. Pick a preset above or add an effect below. Effects run top to bottom.</p>}
        <ol className="space-y-3">
          {chain.map((s, i) => {
            const schema = meta.effects[s.type] ?? {};
            return (
              <li key={s.uid} className="rounded-lg border border-line bg-raise/60 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-sm font-medium">{i + 1}. {nice(s.type)}</h4>
                  <div className="flex gap-1.5">
                    <SmallButton onClick={() => move(i, -1)} disabled={i === 0} aria-label={`Move ${nice(s.type)} up`}>Up</SmallButton>
                    <SmallButton onClick={() => move(i, 1)} disabled={i === chain.length - 1} aria-label={`Move ${nice(s.type)} down`}>Down</SmallButton>
                    <SmallButton tone="danger" onClick={() => setChain(c => c.filter((_, j) => j !== i))} aria-label={`Remove ${nice(s.type)}`}>Remove</SmallButton>
                  </div>
                </div>
                <div className="mt-3 grid gap-x-5 gap-y-3 sm:grid-cols-2">
                  {Object.entries(schema).map(([k, p]) => {
                    const v = s.params[k] ?? p.default, step = stepSize(p.min, p.max);
                    return (
                      <label key={k} className="block text-xs text-mute">
                        <span className="flex justify-between gap-2"><span>{p.label}</span><span className="tabular-nums text-text">{Number(v.toFixed(2))}</span></span>
                        <input type="range" min={p.min} max={p.max} step={step} value={v} onChange={e => patch(i, k, Number(e.target.value))} className="mt-1 h-8 w-full accent-[var(--color-accent)]" />
                      </label>
                    );
                  })}
                </div>
              </li>
            );
          })}
        </ol>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Select aria-label="Effect to add" value={add} onChange={e => setAdd(e.target.value)} className={cx(tall, "!w-auto min-w-40")}>{types.map(t => <option key={t} value={t}>{nice(t)}</option>)}</Select>
          <SmallButton onClick={() => add && setChain(c => [...c, { ...stepFor(add, meta.effects[add]), uid: ++uid.current }])}>Add effect</SmallButton>
          {!!chain.length && <SmallButton tone="quiet" onClick={() => { setChain([]); setPreset(""); }}>Clear</SmallButton>}
        </div>
      </div>

      <div className="space-y-2 border-t border-line pt-4">
        <div className="flex flex-wrap items-center gap-2">
          <SmallButton onClick={() => setPreviewOn(p => !p)} disabled={!chain.length} aria-pressed={previewOn}>{previewOn ? "Stop previewing" : "Preview 8 s"}</SmallButton>
          <button type="button" onClick={() => void apply()} disabled={!chain.length || busy !== null} className={btn("accent")}>{busy === "apply" ? "Applying…" : "Apply as new version"}</button>
        </div>
        {previewOn && previewSrc && <audio key={previewSrc} controls autoPlay className="w-full" src={previewSrc} aria-label="Effects preview, first 8 seconds" />}
        {previewOn && !previewSrc && chain.length > 0 && <p className="text-xs text-mute">Updating preview…</p>}
        <div className="flex flex-wrap items-center gap-2 pt-2">
          <Input aria-label="Preset name" value={name} onChange={e => setName(e.target.value)} placeholder="Name this chain" maxLength={40} className={cx(tall, "!w-auto min-w-44 flex-1 sm:max-w-64")} />
          <SmallButton onClick={() => void saveAs()} disabled={!name.trim() || !chain.length || busy !== null}>Save as preset</SmallButton>
        </div>
        <ErrorBox message={err} />
        {note && <p role="status" className="text-sm text-accent">{note}</p>}
      </div>

      {applied && (
        <div className="space-y-3 rounded-lg border border-accent/40 bg-accent-dim/20 p-3" data-testid="effects-result">
          <p role="status" className="text-sm">New version <span className="font-medium">{applied.stamp}</span> created. The original is unchanged.</p>
          <audio controls preload="none" className="w-full" src={asset(applied.files.wav ?? `/api/history/${applied.stamp}/wav`)} aria-label="New version" />
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <ExportMenu stamp={applied.stamp} hasSrt={!!applied.files.srt} />
            <Link href="/history" className="text-accent underline">Open in History</Link>
          </div>
        </div>
      )}
    </div>
  );
}
