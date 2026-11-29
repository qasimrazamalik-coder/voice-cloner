"use client";
import { useId } from "react";
import { AdvancedSpec } from "@/lib/api";
import { show, useT } from "@/lib/i18n";
import { useApp } from "@/lib/store";
import { SmallButton, tall } from "./controls";
import { Select, cx, inputCls } from "./ui";

/** Urdu text for the backend's known controls, only when its English label is the one we translated; otherwise the backend's own words. */
function useText(k: string, sp: AdvancedSpec) {
  const { t } = useT();
  const known = t.adv.known[k];
  return known && known.en === sp.label ? { label: known.label, help: known.help } : { label: sp.label, help: sp.help };
}

const isBool = (sp: AdvancedSpec) => sp.type === "bool" || typeof sp.default === "boolean";
const decimals = (step: number) => (step >= 1 ? 0 : Math.min(4, Math.ceil(-Math.log10(step))));
/** A step that suits the range when the backend doesn't give one: whole numbers for integer ranges, otherwise ~100 notches. */
function stepOf(sp: AdvancedSpec): number {
  if (sp.step) return sp.step;
  const lo = sp.min ?? 0, hi = sp.max ?? 1;
  const ints = [lo, hi, typeof sp.default === "number" ? sp.default : 0].every(Number.isInteger);
  if (ints && hi - lo >= 4) return 1;
  const raw = (hi - lo) / 100;
  const p = 10 ** Math.floor(Math.log10(raw || 0.01));
  return p;
}

function NumberControl({ k, sp, value, quality, onChange }: { k: string; sp: AdvancedSpec; value: number | undefined; quality: string; onChange: (v: number | undefined) => void }) {
  const id = useId();
  const { t } = useT(); const a = t.adv; const { label, help } = useText(k, sp);
  const step = sp.type === "int" ? Math.max(1, Math.round(sp.step ?? 1)) : stepOf(sp), d = decimals(step);
  const autoEntry = Object.entries(sp.by_quality ?? {}).find(([q]) => q.startsWith(quality));
  const auto = autoEntry?.[1], qualityLabel = autoEntry?.[0] ?? quality;
  const lo = sp.min ?? 0, hi = sp.max ?? Math.max(1, typeof sp.default === "number" ? sp.default * 2 : 1);
  const def = typeof sp.default === "number" ? sp.default : null;
  const shown = value ?? def ?? auto ?? lo;
  const clamp = (v: number) => Math.min(hi, Math.max(lo, v));
  const set = (v: number) => { if (!Number.isFinite(v)) return; const c = Number(clamp(v).toFixed(d)); onChange(def != null && c === def ? undefined : c); };
  const changed = value !== undefined;
  return (
    <div className="min-w-0" data-testid={`adv-${k}`}>
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-xs font-medium uppercase tracking-wider text-mute">{label}</label>
        <span className={cx("text-xs", changed ? "text-accent" : "text-mute")}>{changed ? a.changed : def == null ? a.auto : a.default}</span>
      </div>
      <div className="mt-1.5 flex items-center gap-3">
        <input type="range" min={lo} max={hi} step={step} value={shown} onChange={e => set(Number(e.target.value))}
          aria-label={a.slider(label)} aria-valuetext={changed || def != null ? shown.toFixed(d) : auto != null ? a.autoValue(auto) : a.auto} className={cx("min-w-0 flex-1 accent-[var(--color-accent)]", !changed && def == null && "opacity-50")} />
        <input id={id} type="number" inputMode="decimal" min={lo} max={hi} step={step} value={changed || def != null ? shown : ""} placeholder={auto != null ? a.autoN(auto) : a.auto}
          onChange={e => { if (e.target.value === "") onChange(undefined); else set(Number(e.target.value)); }}
          aria-describedby={`${id}-help`} dir="ltr" className={cx(inputCls, tall, "w-28 shrink-0")} />
      </div>
      <p id={`${id}-help`} className="mt-1 text-[11px] text-mute">
        {help}{def != null ? a.defaultIs(String(def)) : /preset|پری سیٹ/i.test(help) ? "" : a.followsPreset}{def == null && auto != null && !changed && a.nowFrom(auto, show(t.quality, qualityLabel))}
        {changed && <button type="button" onClick={() => onChange(undefined)} className="ms-2 inline-flex min-h-11 items-center text-accent underline sm:min-h-0">{t.common.reset}</button>}
      </p>
    </div>
  );
}

function BoolControl({ k, sp, value, onChange }: { k: string; sp: AdvancedSpec; value: boolean | undefined; onChange: (v: boolean | undefined) => void }) {
  const id = useId();
  const { t } = useT(); const a = t.adv; const { label: name, help } = useText(k, sp);
  const def = typeof sp.default === "boolean" ? sp.default : null;
  const v = value ?? def;
  const label = (b: boolean | null) => (b == null ? a.auto : b ? a.on : a.off);
  return (
    <div className="min-w-0" data-testid={`adv-${k}`}>
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-xs font-medium uppercase tracking-wider text-mute">{name}</label>
        <span className={cx("text-xs", value !== undefined ? "text-accent" : "text-mute")}>{value !== undefined ? a.changed : a.default}</span>
      </div>
      <Select id={id} className={cx(tall, "mt-1.5")} aria-describedby={`${id}-help`} value={v == null ? "auto" : v ? "on" : "off"}
        onChange={e => { const n = e.target.value === "auto" ? null : e.target.value === "on"; onChange(n === def || n == null ? undefined : n); }}>
        {def == null && <option value="auto">{a.autoOpt}</option>}
        <option value="on">{a.on}{def === true ? a.defaultTag : ""}</option>
        <option value="off">{a.off}{def === false ? a.defaultTag : ""}</option>
      </Select>
      <p id={`${id}-help`} className="mt-1 text-[11px] text-mute">{help}{def != null && a.defaultIs(label(def).toLowerCase())}</p>
    </div>
  );
}

/** "Advanced cloning": controls generated from the backend's `status.advanced`. Only values the user changes are sent. Hidden on backends that don't describe any. */
export default function AdvancedPanel() {
  const { status, s, set } = useApp();
  const { t } = useT(); const a = t.adv;
  const spec = status?.advanced;
  if (!spec || !Object.keys(spec).length) return null;
  const changed = Object.keys(s.advanced ?? {}).filter(k => k in spec);
  const put = (k: string, v: number | boolean | undefined) => {
    const next = { ...(s.advanced ?? {}) };
    if (v === undefined) delete next[k]; else next[k] = v;
    set({ advanced: next });
  };
  return (
    <details className="group rounded-xl border border-line bg-panel" data-testid="advanced-panel">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 px-5 py-3 [&::-webkit-details-marker]:hidden">
        <span>
          <span className="text-sm font-semibold tracking-wide">{a.title}</span>
          <span className="ms-2 text-xs text-mute">{changed.length ? a.nChanged(changed.length) : a.allDefault}</span>
        </span>
        <svg aria-hidden viewBox="0 0 12 12" className="size-3 shrink-0 text-mute transition-transform group-open:rotate-180 motion-reduce:transition-none"><path d="M2 4.5 6 8.5l4-4" fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>
      </summary>
      <div className="border-t border-line px-5 pb-5 pt-4">
        <p className="text-xs text-mute">{a.intro}</p>
        <div className="mt-4 grid gap-5 sm:grid-cols-2">
          {Object.entries(spec).map(([k, sp]) => isBool(sp)
            ? <BoolControl key={k} k={k} sp={sp} value={typeof s.advanced?.[k] === "boolean" ? (s.advanced[k] as boolean) : undefined} onChange={v => put(k, v)} />
            : <NumberControl key={k} k={k} sp={sp} quality={s.quality} value={typeof s.advanced?.[k] === "number" ? (s.advanced[k] as number) : undefined} onChange={v => put(k, v)} />)}
        </div>
        {changed.length > 0 && <div className="mt-4"><SmallButton onClick={() => set({ advanced: {} })}>{a.resetAll}</SmallButton></div>}
      </div>
    </details>
  );
}
