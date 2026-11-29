"use client";
import { ReactNode, useEffect, useRef, useState } from "react";
import { copyText } from "@/lib/clipboard";
import { useT } from "@/lib/i18n";
import { cx } from "./ui";

const base = "inline-flex min-h-11 items-center justify-center rounded-lg px-3 text-sm transition disabled:cursor-not-allowed disabled:opacity-40 sm:min-h-9";
const tone = {
  ghost: "border border-line bg-raise text-text hover:border-mute",
  quiet: "text-mute hover:text-text",
  accent: "bg-accent font-semibold text-ink hover:brightness-110",
  danger: "border border-bad/40 bg-bad/10 text-bad hover:bg-bad/20",
};
export const btn = (t: keyof typeof tone = "ghost", extra?: string) => cx(base, tone[t], extra);

export function SmallButton({ tone: t = "ghost", className, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { tone?: keyof typeof tone }) {
  return <button type="button" {...p} className={btn(t, className)} />;
}

/** Two-step destructive action: the first press asks, the second does it. Escape or Cancel backs out. */
export function ConfirmButton({ label, confirmLabel, onConfirm, disabled, ariaLabel }: { label: string; confirmLabel?: string; onConfirm: () => void; disabled?: boolean; ariaLabel?: string }) {
  const { t } = useT();
  const [ask, setAsk] = useState(false);
  const yes = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (ask) yes.current?.focus(); }, [ask]);
  if (!ask) return <button type="button" onClick={() => setAsk(true)} disabled={disabled} aria-label={ariaLabel} className={btn("ghost", "!text-bad hover:!border-bad/50")}>{label}</button>;
  return (
    <span role="group" aria-label={t.common.confirm} onKeyDown={e => { if (e.key === "Escape") setAsk(false); }} className="inline-flex flex-wrap items-center gap-2">
      <button ref={yes} type="button" onClick={() => { setAsk(false); onConfirm(); }} className={btn("danger", "font-semibold")}>{confirmLabel ?? t.common.yesDelete}</button>
      <SmallButton onClick={() => setAsk(false)}>{t.common.cancel}</SmallButton>
    </span>
  );
}

export function CopyButton({ text, label, copiedLabel, className, ariaLabel, tone: t = "ghost" }: { text: string | (() => string); label?: string; copiedLabel?: string; className?: string; ariaLabel?: string; tone?: keyof typeof tone }) {
  const { t: d } = useT();
  const [state, setState] = useState<"idle" | "ok" | "fail">("idle");
  useEffect(() => { if (state === "idle") return; const id = setTimeout(() => setState("idle"), 1800); return () => clearTimeout(id); }, [state]);
  return (
    <SmallButton tone={t} className={className} aria-label={ariaLabel}
      onClick={async () => setState(await copyText(typeof text === "function" ? text() : text) ? "ok" : "fail")}>
      <span aria-live="polite">{state === "ok" ? copiedLabel ?? d.common.copied : state === "fail" ? d.common.pressCtrlC : label ?? d.common.copy}</span>
    </SmallButton>
  );
}

/** Horizontal input-level bar. Moves with the voice, so it needs no animation of its own. */
export function LevelMeter({ level, active, label }: { level: number; active: boolean; label?: string }) {
  const { t } = useT();
  return (
    <div role="meter" aria-label={label ?? t.common.micLevel} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(level * 100)} className="h-2 w-full overflow-hidden rounded-full bg-raise">
      <div className={cx("h-full rounded-full", level > 0.92 ? "bg-bad" : level > 0.75 ? "bg-warn" : "bg-accent", !active && "opacity-30")} style={{ width: `${Math.max(active ? 2 : 0, Math.round(level * 100))}%` }} />
    </div>
  );
}

export function Notice({ tone: t = "info", children }: { tone?: "info" | "warn" | "ok"; children: ReactNode }) {
  const c = { info: "border-line bg-raise text-text", warn: "border-warn/40 bg-warn/10 text-warn", ok: "border-accent/40 bg-accent-dim/30 text-text" }[t];
  return <div className={cx("rounded-lg border px-3 py-2.5 text-sm", c)}>{children}</div>;
}

/** Checkbox with a 44px tap row on touch screens. */
export function Check({ checked, onChange, label, className }: { checked: boolean; onChange: (v: boolean) => void; label: string; className?: string }) {
  return (
    <label className={cx("flex min-h-11 cursor-pointer items-center gap-2 text-sm sm:min-h-8", className)}>
      <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} className="size-4 accent-[var(--color-accent)]" />
      {label}
    </label>
  );
}
export const tall = "min-h-11 sm:min-h-0";

/** The required "I have the right to clone this voice" checkbox shown wherever a voice is created, imported or promoted. */
export function Consent({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  const { t } = useT();
  return (
    <label data-testid="consent" className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-line bg-raise/60 p-3 text-sm leading-snug">
      <input type="checkbox" required checked={checked} onChange={e => onChange(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--color-accent)]" />
      <span>{t.common.consent}</span>
    </label>
  );
}
