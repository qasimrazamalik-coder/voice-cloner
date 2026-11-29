"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode } from "react";
import { useApp } from "@/lib/store";
import { cx } from "./ui";

const NAV = [
  ["/", "Studio"], ["/voices", "Voices"], ["/captures", "Captures"], ["/live", "Live"], ["/compare", "Compare"], ["/train", "Train"], ["/history", "History"], ["/assistant", "Assistant"], ["/settings", "Settings"],
] as const;

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { status, error } = useApp();
  const noGpu = status?.gpu.includes("No GPU");
  return (
    <div className="mx-auto max-w-6xl px-4 pb-24 sm:px-6">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-accent focus:px-4 focus:py-2 focus:text-ink">Skip to content</a>
      <header className="flex flex-wrap items-center justify-between gap-3 py-6">
        <Link href="/" className="text-lg font-semibold tracking-tight">Voice Cloner <span className="text-mute font-normal">· Urdu + English</span></Link>
        <nav aria-label="Main" className="-mx-1 flex max-w-full gap-1 overflow-x-auto rounded-xl border border-line bg-panel p-1 [scrollbar-width:none]">
          {NAV.map(([href, label]) => (
            <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
              className={cx("flex min-h-11 shrink-0 items-center rounded-lg px-3 text-sm transition sm:min-h-9", path === href ? "bg-raise text-text" : "text-mute hover:text-text")}>
              {label}
            </Link>
          ))}
        </nav>
      </header>
      {error && (
        <p role="alert" className="mb-6 rounded-lg border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">
          Can’t reach the API ({error}). Start it with <code className="rounded bg-raise px-1.5 py-0.5">python -m voice_cloner api</code>.
        </p>
      )}
      {noGpu && <p className="mb-6 rounded-lg border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">No GPU detected — rendering will be very slow or fail. Run the API on a CUDA machine (Colab works).</p>}
      <main id="main" tabIndex={-1} className="space-y-6 outline-none">{children}</main>
    </div>
  );
}
