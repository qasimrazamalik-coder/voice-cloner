"use client";
import { ReactNode } from "react";
import { useT } from "@/lib/i18n";

export const cx = (...a: (string | false | null | undefined)[]) => a.filter(Boolean).join(" ");

export function Card({ title, hint, children, className }: { title?: string; hint?: string; children: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-xl border border-line bg-panel p-5", className)}>
      {title && <h2 className="text-sm font-semibold tracking-wide text-text">{title}</h2>}
      {hint && <p className="mt-1 text-xs text-mute">{hint}</p>}
      <div className={title ? "mt-4" : ""}>{children}</div>
    </section>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block text-xs text-mute">
      <span className="mb-1.5 block font-medium uppercase tracking-wider">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-mute/80">{hint}</span>}
    </label>
  );
}

const field = "w-full rounded-lg border border-line bg-raise px-3 py-2 text-sm text-text placeholder:text-mute/60 disabled:opacity-50";
export const inputCls = field;
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(field, p.className)} />;
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(field, p.className)} />;

export function Button({ variant = "primary", className, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" }) {
  const v = {
    primary: "bg-accent text-ink hover:brightness-110 font-semibold",
    ghost: "border border-line bg-raise text-text hover:border-mute",
    danger: "border border-bad/40 bg-bad/10 text-bad hover:bg-bad/20",
  }[variant];
  return <button {...p} className={cx("rounded-lg px-4 py-2 text-sm transition disabled:cursor-not-allowed disabled:opacity-40", v, className)} />;
}

export function Progress({ frac, desc, running, onCancel, cancelling }: { frac: number; desc: string; running: boolean; onCancel?: () => void; cancelling?: boolean }) {
  const { t } = useT();
  if (!running) return null;
  return (
    <div role="status" aria-live="polite" className="space-y-1.5">
      <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(frac * 100)} aria-label={t.common.progress} className="h-1.5 overflow-hidden rounded-full bg-raise">
        <div className="h-full rounded-full bg-accent transition-all duration-300 motion-reduce:transition-none" style={{ width: `${Math.round(frac * 100)}%` }} />
      </div>
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-mute">{cancelling ? t.common.cancelling : desc}</p>
        {onCancel && <button type="button" onClick={onCancel} disabled={cancelling} className="min-h-11 shrink-0 rounded-lg border border-line px-3 text-xs text-mute hover:border-mute hover:text-text disabled:opacity-50 sm:min-h-8">{t.common.cancel}</button>}
      </div>
    </div>
  );
}

export function ErrorBox({ message }: { message: string | null }) {
  if (!message) return null;
  return <p role="alert" className="rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">{message}</p>;
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} className="size-4 accent-[var(--color-accent)]" />
      {label}
    </label>
  );
}

export function Slider({ label, value, min, max, step, onChange }: { label: string; value: number; min: number; max: number; step: number; onChange: (v: number) => void }) {
  return (
    <Field label={`${label} · ${value.toFixed(2)}`}>
      <input type="range" min={min} max={max} step={step} value={value} onChange={e => onChange(Number(e.target.value))} className="w-full accent-[var(--color-accent)]" />
    </Field>
  );
}

export const BADGE: Record<string, string> = { "🟢": "Strong", "🟡": "Fair", "🔴": "Weak", "⚪": "Unscored" };
