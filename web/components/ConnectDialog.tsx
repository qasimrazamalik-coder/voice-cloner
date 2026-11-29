"use client";
import { useEffect, useRef, useState } from "react";
import { cancelConnect, confirmConnect, PairUsedError, PendingConnect, pendingConnect } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { useApp } from "@/lib/store";
import { btn } from "./controls";

/** Blocking confirm for a connect link that would point the studio at a different backend. Nothing is sent to the new address
 *  until Connect; Cancel keeps the current setup. A same-address pairing link is completed without asking. */
export default function ConnectDialog() {
  const { refresh } = useApp();
  const { t } = useT(); const x = t.connect;
  const [p, setP] = useState<PendingConnect | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const cancelBtn = useRef<HTMLButtonElement>(null), okBtn = useRef<HTMLButtonElement>(null);

  const go = async (v: PendingConnect) => {
    setBusy(true); setErr(null);
    try {
      await confirmConnect();
      if (v.same) { setP(null); await refresh(); } else window.location.reload();
    } catch (e) {
      setP(v);
      setErr(e instanceof PairUsedError ? x.pairUsed : x.pairFailed(e instanceof Error ? e.message : String(e)));
    } finally { setBusy(false); }
  };
  useEffect(() => { const v = pendingConnect(); if (!v) return; if (v.same) void go(v); else setP(v); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (p) (err ? okBtn : cancelBtn).current?.focus(); }, [p, err]);

  if (!p) return null;
  const done = () => { if (p.same) setP(null); else window.location.reload(); };
  const cancel = () => { cancelConnect(); setP(null); };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/80 p-4" onKeyDown={e => { if (e.key === "Escape") (err ? done() : !busy && cancel()); }}>
      <div role="alertdialog" aria-modal="true" aria-labelledby="connect-h" aria-describedby="connect-d" data-testid="connect-dialog"
        className="w-full max-w-md rounded-xl border border-line bg-panel p-5 shadow-xl shadow-black/40">
        <h2 id="connect-h" className="text-base font-semibold">{x.title}</h2>
        <div id="connect-d" className="mt-3 space-y-3 text-sm">
          <p>{x.ask} <code dir="ltr" className="break-all rounded bg-raise px-1.5 py-0.5 font-mono text-text">{p.api}</code></p>
          <p className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-warn">{x.warn}</p>
          {err && <p role="alert" className="rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-bad">{err}</p>}
        </div>
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          {err ? <>
            <a href="/settings" className={btn("ghost")}>{x.openSettings}</a>
            <button ref={okBtn} type="button" onClick={done} className={btn("accent")}>{x.ok}</button>
          </> : <>
            <button ref={cancelBtn} type="button" onClick={cancel} disabled={busy} className={btn("ghost")}>{x.cancel}</button>
            <button type="button" onClick={() => void go(p)} disabled={busy} className={btn("accent")}>{busy ? x.connecting : x.connect}</button>
          </>}
        </div>
      </div>
    </div>
  );
}
