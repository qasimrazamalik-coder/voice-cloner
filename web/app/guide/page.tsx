"use client";
import { ReactNode } from "react";
import { useT } from "@/lib/i18n";
import { guideEn, guideUr } from "@/lib/i18n-guide";

function Section({ id, n, title, children }: { id: string; n: number; title: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-6 rounded-xl border border-line bg-panel p-5 sm:p-6">
      <h2 id={`${id}-h`} className="text-base font-semibold tracking-tight"><span className="me-2 text-mute">{n}.</span>{title}</h2>
      <div className="mt-3 space-y-3 text-sm leading-relaxed text-text/90">{children}</div>
    </section>
  );
}

export default function Guide() {
  const { lang, t } = useT();
  const sections = Object.entries(lang === "ur" ? guideUr : guideEn);
  return (
    <>
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{t.guideUi.title}</h1>
        <p className="mt-1 max-w-2xl text-sm text-mute">{t.guideUi.intro}</p>
      </div>

      <nav aria-labelledby="toc-h" className="rounded-xl border border-line bg-panel p-5">
        <h2 id="toc-h" className="text-sm font-semibold">{t.guideUi.toc}</h2>
        <ol className="mt-3 grid gap-x-6 gap-y-0.5 text-sm sm:grid-cols-2">
          {sections.map(([id, s], i) => (
            <li key={id}><a href={`#${id}`} className="flex min-h-11 items-center text-accent hover:underline sm:min-h-8"><span className="me-2 w-5 text-mute">{i + 1}.</span>{s.title}</a></li>
          ))}
        </ol>
      </nav>

      {sections.map(([id, s], i) => <Section key={id} id={id} n={i + 1} title={s.title}>{s.body}</Section>)}
    </>
  );
}
