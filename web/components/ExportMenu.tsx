"use client";
import { useEffect, useId, useRef, useState } from "react";
import { asset, bundlePath, exportPath } from "@/lib/api";
import { useExportMeta } from "@/lib/useExportMeta";
import { Check, SmallButton, btn, tall } from "./controls";
import { Field, Select, cx } from "./ui";

/** Export popover for one history entry: format, sample rate, loudness, effects preset, an 8 second preview, a download and a zip bundle. On phones it opens as a sheet from the bottom edge. */
export default function ExportMenu({ stamp, hasSrt = true, align = "left" }: { stamp: string; hasSrt?: boolean; align?: "left" | "right" }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null), trigger = useRef<HTMLButtonElement>(null), panel = useRef<HTMLDivElement>(null);
  const { meta, error, reload, fallback } = useExportMeta(open);
  const m = meta ?? fallback;
  const [format, setFormat] = useState("wav");
  const [rate, setRate] = useState("");
  const [normalize, setNormalize] = useState(false);
  const [preset, setPreset] = useState("");
  const [preview, setPreview] = useState(false);
  const [zipFormats, setZipFormats] = useState<string[]>(["wav", "mp3"]);
  const [stems, setStems] = useState(true);
  const [srt, setSrt] = useState(true);

  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLElement>("select, button, input")?.focus();
    const down = (e: MouseEvent) => { if (root.current && !root.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); trigger.current?.focus(); } };
    document.addEventListener("mousedown", down); document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [open]);
  useEffect(() => setPreview(false), [format, rate, normalize, preset, open]);

  const opts = { format, sampleRate: rate, normalize, preset };
  const fmt = m.formats.find(f => f.id === format);
  const toggleFmt = (f: string) => setZipFormats(z => (z.includes(f) ? z.filter(x => x !== f) : [...z, f]));

  return (
    <div ref={root} className="relative inline-block">
      <button ref={trigger} type="button" aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(o => !o)} className={btn("ghost", "gap-2")}>
        Export options
        <svg aria-hidden viewBox="0 0 12 12" className={cx("size-3 transition-transform motion-reduce:transition-none", open && "rotate-180")}><path d="M2 4.5 6 8.5l4-4" fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>
      </button>
      {open && (
        <>
          <div aria-hidden className="fixed inset-0 z-30 bg-ink/70 sm:hidden" />
          <div ref={panel} id={id} role="dialog" aria-label={`Export options for ${stamp}`}
            className={cx("fixed inset-x-3 bottom-3 z-40 max-h-[85dvh] overflow-y-auto overscroll-contain rounded-xl border border-line bg-panel p-4 shadow-xl shadow-black/40 sm:absolute sm:inset-x-auto sm:bottom-auto sm:top-full sm:mt-2 sm:w-[360px]", align === "right" ? "sm:right-0" : "sm:left-0")}>
            <div className="flex items-center justify-between sm:hidden">
              <p className="text-sm font-semibold">Export</p>
              <SmallButton tone="quiet" onClick={() => { setOpen(false); trigger.current?.focus(); }}>Close</SmallButton>
            </div>
            {error && <p className="mb-3 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-xs text-warn">Couldn’t load all export options ({error}). WAV and MP3 still work. <button type="button" onClick={reload} className="underline">Retry</button></p>}
            <div className="grid grid-cols-2 gap-3">
              <Field label="Format"><Select className={tall} value={format} onChange={e => setFormat(e.target.value)}>{m.formats.map(f => <option key={f.id} value={f.id}>{f.label}</option>)}</Select></Field>
              <Field label="Sample rate"><Select className={tall} value={rate} onChange={e => setRate(e.target.value)}><option value="">Original</option>{m.sample_rates.map(r => <option key={r} value={r}>{r.toLocaleString()} Hz</option>)}</Select></Field>
            </div>
            <div className="mt-3 space-y-3">
              <Field label="Effects preset">
                <Select className={tall} value={preset} onChange={e => setPreset(e.target.value)} disabled={!m.presets.length}>
                  <option value="">None</option>
                  {m.presets.map(p => <option key={p.name} value={p.name}>{p.name}{p.builtin ? "" : " (yours)"}</option>)}
                </Select>
              </Field>
              <Check checked={normalize} onChange={setNormalize} label="Normalise loudness" />
            </div>

            <div className="mt-4 space-y-2 border-t border-line pt-4">
              <div className="flex flex-wrap items-center gap-2">
                <SmallButton onClick={() => setPreview(p => !p)} aria-pressed={preview}>{preview ? "Hide preview" : "Preview 8 s"}</SmallButton>
                <a href={asset(exportPath(stamp, opts))} download className={btn("accent")}>Download {fmt?.label ?? format.toUpperCase()}</a>
              </div>
              {preview && <audio key={asset(exportPath(stamp, { ...opts, preview: true }))} controls autoPlay className="w-full" src={asset(exportPath(stamp, { ...opts, preview: true }))} aria-label="Export preview, first 8 seconds" />}
              {fmt?.lossy && <p className="text-xs text-mute">{fmt.label} is lossy: smaller file, some detail removed.</p>}
            </div>

            <div role="group" aria-labelledby={`${id}-zip`} className="mt-4 space-y-3 border-t border-line pt-4">
              <p id={`${id}-zip`} className="text-xs font-medium text-mute">Bundle (zip)</p>
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                {m.formats.map(f => (
                  <label key={f.id} className="flex min-h-11 cursor-pointer items-center gap-2 text-sm sm:min-h-8">
                    <input type="checkbox" checked={zipFormats.includes(f.id)} onChange={() => toggleFmt(f.id)} className="size-4 accent-[var(--color-accent)]" />{f.label}
                  </label>
                ))}
              </div>
              <div className="flex flex-wrap gap-x-4">
                <Check checked={stems} onChange={setStems} label="One file per sentence" />
                {hasSrt && <Check checked={srt} onChange={setSrt} label="Subtitles (SRT)" />}
              </div>
              <a href={asset(bundlePath(stamp, { formats: zipFormats, stems, srt: hasSrt && srt }))} download className={btn("ghost")}>Download bundle (zip)</a>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
