"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import { hasSavedApi } from "@/lib/api";
import { Dict, Lang, useT } from "@/lib/i18n";
import { useApp } from "@/lib/store";
import { cx } from "./ui";
import ConnectDialog from "./ConnectDialog";

const NAV: [string, keyof Dict["nav"]][] = [
  ["/", "studio"], ["/guide", "guide"], ["/voices", "voices"], ["/multi", "multi"], ["/captures", "captures"], ["/live", "live"], ["/compare", "compare"],
  ["/train", "train"], ["/history", "history"], ["/assistant", "assistant"], ["/settings", "settings"],
];

const DISMISS_KEY = "voice-cloner.offline-banner-dismissed";
/** "🟢 **NVIDIA T4** · VRAM …" → "NVIDIA T4". */
const gpuName = (gpu: string) => (gpu.match(/\*\*(.+?)\*\*/)?.[1] ?? gpu.split("·")[0].replace(/[^\w\s().-]/g, "")).trim();

function ConnPill() {
  const { status, errorStatus, conn } = useApp();
  const { t } = useT();
  const label = conn === "checking" ? t.shell.checking : conn === "offline" ? t.shell.offline
    : status ? t.shell.connectedGpu(gpuName(status.gpu)) : errorStatus === 401 || errorStatus === 429 ? t.shell.keyNeeded : t.shell.connected;
  const dot = conn === "online" && (errorStatus === 401 || errorStatus === 429) ? "bg-warn" : conn === "online" && status ? (status.gpu.includes("No GPU") ? "bg-warn" : "bg-accent") : conn === "offline" ? "bg-bad" : "bg-mute";
  return (
    <Link href="/settings" data-testid="conn-pill" title={t.shell.pillTitle} aria-label={t.shell.pillAria(label)}
      className="inline-flex min-h-11 max-w-[16rem] items-center gap-2 rounded-full border border-line bg-panel px-3 text-xs text-mute hover:border-mute hover:text-text sm:min-h-8">
      <span aria-hidden className={cx("size-2 shrink-0 rounded-full", dot, conn === "checking" && "animate-pulse")} />
      <span role="status" className="truncate"><bdi>{label}</bdi></span>
    </Link>
  );
}

/** English | اردو. A radio group, so screen readers announce which language is active. */
function LangToggle() {
  const { lang, setLang, t } = useT();
  const opts: [Lang, string][] = [["en", "English"], ["ur", "اردو"]];
  return (
    <div role="radiogroup" aria-label={t.langSwitch} data-testid="lang-toggle" className="inline-flex shrink-0 rounded-full border border-line bg-panel p-0.5">
      {opts.map(([l, label]) => (
        <button key={l} type="button" role="radio" aria-checked={lang === l} lang={l} dir={l === "ur" ? "rtl" : "ltr"} onClick={() => setLang(l)}
          className={cx("inline-flex min-h-10 items-center rounded-full px-3 text-xs transition sm:min-h-7", l === "ur" && "urdu-ui", lang === l ? "bg-raise text-text" : "text-mute hover:text-text")}>
          {label}
        </button>
      ))}
    </div>
  );
}

function OfflineBanner() {
  const { conn } = useApp();
  const { t } = useT();
  const [dismissed, setDismissed] = useState(true);
  const [firstVisit, setFirstVisit] = useState(false);
  useEffect(() => {
    try { setDismissed(sessionStorage.getItem(DISMISS_KEY) === "1"); } catch { setDismissed(false); }
    setFirstVisit(!hasSavedApi());
  }, []);
  if (conn !== "offline" || dismissed) return null;
  const dismiss = () => { setDismissed(true); try { sessionStorage.setItem(DISMISS_KEY, "1"); } catch { /* private mode */ } };
  return (
    <section aria-label={t.shell.bannerAria} data-testid="offline-banner" className="mb-6 rounded-xl border border-warn/40 bg-warn/10 px-4 py-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <p className="text-sm font-semibold text-warn">{t.shell.bannerTitle}</p>
          <p className="mt-1 text-xs text-text/80">{firstVisit ? t.shell.bannerNew : t.shell.bannerSaved}</p>
        </div>
        <button type="button" onClick={dismiss} aria-label={t.shell.dismissAria} className="min-h-11 shrink-0 rounded-lg px-3 text-xs text-mute hover:text-text sm:min-h-8">{t.shell.dismiss}</button>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Link href="/guide#start" className="inline-flex min-h-11 items-center rounded-lg bg-accent px-3 text-sm font-semibold text-ink hover:brightness-110 sm:min-h-9">{t.shell.openGuide}</Link>
        <Link href="/settings" className="inline-flex min-h-11 items-center rounded-lg border border-line bg-raise px-3 text-sm text-text hover:border-mute sm:min-h-9">{t.shell.setAddress}</Link>
      </div>
    </section>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { status, error, errorStatus, conn } = useApp();
  const { t } = useT();
  const noGpu = status?.gpu.includes("No GPU");
  const here = NAV.find(([href]) => href === path)?.[1];
  // Page titles follow the interface language.
  useEffect(() => { document.title = here && here !== "studio" ? `${t.nav[here]} · ${t.appName}` : t.appName; }, [here, t]);
  return (
    <div className="mx-auto max-w-6xl px-4 pb-24 sm:px-6">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:start-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-accent focus:px-4 focus:py-2 focus:text-ink">{t.skip}</a>
      <header className="flex flex-wrap items-center justify-between gap-3 py-6">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
          <Link href="/" className="text-lg font-semibold tracking-tight">{t.appName} <span className="text-mute font-normal">{t.appTagline}</span></Link>
          <ConnPill />
          <LangToggle />
        </div>
        <nav aria-label={t.nav.label} className="-mx-1 flex max-w-full gap-1 overflow-x-auto rounded-xl border border-line bg-panel p-1 [scrollbar-width:none]">
          {NAV.map(([href, key]) => (
            <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
              className={cx("flex min-h-11 shrink-0 items-center rounded-lg px-3 text-sm transition sm:min-h-9", path === href ? "bg-raise text-text" : "text-mute hover:text-text")}>
              {t.nav[key]}
            </Link>
          ))}
        </nav>
      </header>
      <OfflineBanner />
      {error && conn === "online" && (
        <p role="alert" className="mb-6 rounded-lg border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">
          {errorStatus === 429 ? t.shell.locked(error) : errorStatus === 401
            ? <>{t.shell.keyError(error)}<Link href="/settings" className="underline">{t.shell.keyErrorLink}</Link>{t.shell.keyErrorTail}</>
            : t.shell.otherError(error)}
        </p>
      )}
      {noGpu && <p className="mb-6 rounded-lg border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">{t.shell.noGpu}</p>}
      <main id="main" tabIndex={-1} className="space-y-6 outline-none">{children}</main>
      <ConnectDialog />
    </div>
  );
}
