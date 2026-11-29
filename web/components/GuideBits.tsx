"use client";
import Link from "next/link";
import { ReactNode } from "react";
import { useT } from "@/lib/i18n";
import { CopyButton } from "./controls";

/** Building blocks for the guide text (both languages). Commands, paths and code always stay left-to-right. */
export function Cmd({ code, label }: { code: string; label: string }) {
  const { t } = useT();
  return (
    <div className="flex min-w-0 items-start gap-2">
      <pre tabIndex={0} dir="ltr" className="min-w-0 flex-1 overflow-x-auto rounded-lg border border-line bg-raise px-3 py-2.5 text-start font-mono text-xs leading-relaxed"><code>{code}</code></pre>
      <CopyButton text={code} ariaLabel={t.guideUi.copyCmd(label)} />
    </div>
  );
}
export const Steps = ({ children }: { children: ReactNode }) => <ol className="list-decimal space-y-2 ps-5 marker:text-mute">{children}</ol>;
export const Bullets = ({ children }: { children: ReactNode }) => <ul className="list-disc space-y-1.5 ps-5 marker:text-mute">{children}</ul>;
/** A button or menu name as it appears on screen. */
export const K = ({ children }: { children: ReactNode }) => <bdi className="rounded bg-raise px-1.5 py-0.5 text-[0.85em] font-medium text-text">{children}</bdi>;
/** Inline code / path / URL, always LTR. */
export const C = ({ children }: { children: ReactNode }) => <code dir="ltr" className="rounded bg-raise px-1 font-mono text-[0.85em]">{children}</code>;
export const Tip = ({ children }: { children: ReactNode }) => <p className="rounded-lg border border-accent/30 bg-accent-dim/20 px-3 py-2 text-sm">{children}</p>;
export const Warn = ({ children }: { children: ReactNode }) => <p className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">{children}</p>;
export const A = ({ href, children }: { href: string; children: ReactNode }) =>
  href.startsWith("/") || href.startsWith("#") ? <Link href={href} className="text-accent underline">{children}</Link> : <a href={href} target="_blank" rel="noreferrer noopener" className="text-accent underline">{children}</a>;
export const H3 = ({ children, first }: { children: ReactNode; first?: boolean }) => <h3 className={first ? "pt-1 font-semibold" : "pt-3 font-semibold"}>{children}</h3>;
export const ColabButton = ({ href, children }: { href: string; children: ReactNode }) => (
  <a href={href} target="_blank" rel="noreferrer noopener" className="inline-flex min-h-12 items-center gap-2 rounded-lg bg-accent px-5 text-base font-semibold text-ink hover:brightness-110">
    {children} <span aria-hidden>↗</span>
  </a>
);
