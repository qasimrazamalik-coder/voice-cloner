"use client";
import { useEffect, useRef, useState } from "react";
import { Part } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { cx } from "./ui";

const COLOR: Record<string, string> = { "🟢": "var(--color-accent)", "🟡": "var(--color-warn)", "🔴": "var(--color-bad)", "⚪": "var(--color-mute)" };
const BINS = 640;

/** Peak envelope of an audio file, BINS columns, 0..1. Decoded in the browser; no server round trip beyond the file itself. */
async function peaks(url: string, signal: AbortSignal): Promise<{ bins: number[]; duration: number }> {
  const buf = await (await fetch(url, { signal })).arrayBuffer();
  const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  const ctx = new Ctx();
  try {
    const audio = await ctx.decodeAudioData(buf);
    const data = audio.getChannelData(0), step = Math.max(1, Math.floor(data.length / BINS));
    const bins: number[] = [];
    for (let i = 0; i < BINS; i++) {
      let m = 0; const end = Math.min(data.length, (i + 1) * step);
      for (let j = i * step; j < end; j++) { const v = Math.abs(data[j]); if (v > m) m = v; }
      bins.push(m);
    }
    const top = Math.max(...bins, 1e-6);
    return { bins: bins.map(b => b / top), duration: audio.duration };
  } finally { void ctx.close(); }
}

/** The whole render as a waveform, one coloured band per sentence (green/amber/red by judge score). Click a band to jump to it. */
export default function Waveform({ src, parts, selected, onSelect }: { src: string | undefined; parts: Part[]; selected: number; onSelect: (index: number) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const [wave, setWave] = useState<{ bins: number[]; duration: number } | null>(null);
  const [failed, setFailed] = useState(false);
  const [t, setT] = useState(0);
  const { t: d } = useT();

  useEffect(() => {
    const ac = new AbortController(); setWave(null); setFailed(false);
    if (!src) return () => ac.abort();
    peaks(src, ac.signal).then(setWave).catch(() => { if (!ac.signal.aborted) setFailed(true); });
    return () => ac.abort();
  }, [src]);

  useEffect(() => {
    const c = canvas.current; if (!c || !wave) return;
    const dpr = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
    c.width = w * dpr; c.height = h * dpr;
    const g = c.getContext("2d"); if (!g) return;
    g.scale(dpr, dpr); g.clearRect(0, 0, w, h);
    const css = getComputedStyle(c);
    const bar = Math.max(1, w / BINS);
    wave.bins.forEach((v, i) => {
      const x = (i / BINS) * w, time = (i / BINS) * wave.duration;
      const owner = parts.find(p => p.start != null && p.end != null && time >= p.start && time <= p.end);
      g.fillStyle = owner ? css.getPropertyValue(COLOR[owner.badge]?.slice(4, -1) ?? "--color-mute").trim() || "#8791a7" : "#262c3a";
      const bh = Math.max(1, v * (h - 6)); g.fillRect(x, (h - bh) / 2, Math.max(1, bar - 0.5), bh);
    });
  }, [wave, parts]);

  const dur = wave?.duration ?? parts.reduce((m, p) => Math.max(m, p.end ?? 0), 0);
  const seek = (p: Part) => { onSelect(p.index); const a = audio.current; if (a && p.start != null) { a.currentTime = p.start; void a.play().catch(() => undefined); } };

  return (
    // Time runs left to right in both interface languages.
    <div dir="ltr">
      <div className="relative h-24 w-full overflow-hidden rounded-lg border border-line bg-raise" data-testid="waveform">
        <canvas ref={canvas} className="absolute inset-0 h-full w-full" aria-hidden />
        {failed && <p className="absolute inset-0 grid place-items-center text-xs text-mute">{d.wave.unavailable}</p>}
        {dur > 0 && (
          <>
            {parts.map(p => p.start == null || p.end == null ? null : (
              <button key={p.index} type="button" onClick={() => seek(p)} aria-label={d.wave.part(p.index, d.badge[p.badge] ?? p.badge, p.text.slice(0, 40))} aria-pressed={selected === p.index}
                title={`#${p.index} ${d.badge[p.badge] ?? ""}`}
                className={cx("absolute inset-y-0 border-x border-ink/40 transition hover:bg-text/10 focus-visible:bg-text/10", selected === p.index && "bg-text/15 ring-1 ring-inset ring-text/40")}
                style={{ left: `${(p.start / dur) * 100}%`, width: `${((p.end - p.start) / dur) * 100}%`, borderTop: `3px solid ${COLOR[p.badge] ?? COLOR["⚪"]}` }} />
            ))}
            <div className="pointer-events-none absolute inset-y-0 w-px bg-text" style={{ left: `${Math.min(100, (t / dur) * 100)}%` }} />
          </>
        )}
      </div>
      <audio ref={audio} controls className="mt-3 w-full" src={src} onTimeUpdate={e => setT(e.currentTarget.currentTime)} />
    </div>
  );
}
