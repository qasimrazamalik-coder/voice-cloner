"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode } from "react";
import { useApp } from "@/lib/store";
import { cx } from "./ui";

const NAV = [
  ["/", "Studio"], ["/voices", "Voices"], ["/live", "Live"], ["/train", "Train"], ["/history", "History"], ["/settings", "Settings"],
] as const;

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { status, error } = useApp();
  const noGpu = status?.gpu.includes("No GPU");
  return (
    <div className="mx-auto max-w-6xl px-4 pb-24 sm:px-6">
      <header className="flex flex-wrap items-center justify-between gap-3 py-6">
        <Link href="/" className="text-lg font-semibold tracking-tight">Voice Cloner <span className="text-mute font-normal">· Urdu + English</span></Link>
        <nav aria-label="Main" className="flex gap-1 rounded-xl border border-line bg-panel p-1">
          {NAV.map(([href, label]) => (
            <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
              className={cx("rounded-lg px-3 py-1.5 text-sm transition", path === href ? "bg-raise text-text" : "text-mute hover:text-text")}>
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
      <main className="space-y-6">{children}</main>
    </div>
  );
}
