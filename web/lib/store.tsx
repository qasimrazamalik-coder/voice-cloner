"use client";
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { AdvancedValues, ApiError, get, Health, Status } from "./api";

export type Settings = {
  voice: string; language: "Urdu" | "English"; model: string; adapter: string; fallback: boolean;
  quality: string; style: string; speed: number; pause: number; denoise: boolean;
  /** Advanced cloning values the user changed from the backend's defaults (sent as `advanced`). */
  advanced: AdvancedValues;
};
const DEFAULTS: Settings = {
  voice: "", language: "Urdu", model: "", adapter: "", fallback: true, quality: "Final", style: "Natural", speed: 1, pause: 1, denoise: true, advanced: {},
};
const KEY = "voice-cloner.settings.v1";

/** checking: no answer yet · online: the backend answered · offline: the address can't be reached at all. */
export type Conn = "checking" | "online" | "offline";
type Ctx = {
  status: Status | null; error: string | null; refresh: () => Promise<void>; conn: Conn;
  /** HTTP status of the last failed /api/status call (401 = key needed), null when it succeeded or nothing answered. */
  errorStatus: number | null;
  s: Settings; set: (p: Partial<Settings>) => void;
};
const C = createContext<Ctx | null>(null);

export function Provider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [s, setS] = useState<Settings>(DEFAULTS);
  const [conn, setConn] = useState<Conn>("checking");
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const statusRef = useRef<Status | null>(null); statusRef.current = status;
  const connRef = useRef<Conn>("checking"); connRef.current = conn;

  useEffect(() => {
    try { const raw = localStorage.getItem(KEY); if (raw) setS(v => ({ ...v, ...JSON.parse(raw) })); } catch { /* private mode */ }
  }, []);

  const refresh = useCallback(async () => {
    try { setStatus(await get<Status>("/api/status")); setError(null); setErrorStatus(null); setConn("online"); }
    catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setErrorStatus(e instanceof ApiError ? e.status : null);
      // fetch throws a TypeError when nothing answers (wrong address, backend off, blocked by the browser); an HTTP error means it is reachable.
      setConn(e instanceof TypeError ? "offline" : "online");
    }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);

  // Keep the connection pill honest without spamming: a cheap /api/health every 15 s (backing off to 60 s while
  // unreachable), paused in background tabs, and an immediate check when the tab regains focus.
  useEffect(() => {
    let delay = 15_000, timer: ReturnType<typeof setTimeout> | undefined, busy = false, gone = false;
    const schedule = () => { clearTimeout(timer); if (!gone) timer = setTimeout(() => void tick(), delay); };
    const tick = async () => {
      if (busy || gone) return;
      if (document.visibilityState === "hidden") { schedule(); return; }
      busy = true;
      let ok: boolean;
      try { await get<Health>("/api/health"); ok = true; } catch (e) { ok = !(e instanceof TypeError); }
      if (ok) { delay = 15_000; if (!statusRef.current || connRef.current === "offline") await refresh(); else setConn("online"); }
      else { setConn("offline"); delay = Math.min(delay * 2, 60_000); }
      busy = false;
      if (!gone) schedule();
    };
    const wake = () => { if (document.visibilityState !== "hidden") void tick(); };
    window.addEventListener("focus", wake); document.addEventListener("visibilitychange", wake);
    schedule();
    return () => { gone = true; clearTimeout(timer); window.removeEventListener("focus", wake); document.removeEventListener("visibilitychange", wake); };
  }, [refresh]);

  // Fill in defaults once the API tells us what exists; drop saved choices that no longer exist.
  useEffect(() => {
    if (!status) return;
    setS(v => ({
      ...v,
      model: status.models.some(m => m.label === v.model) || v.model === status.auto ? v.model : status.auto,
      adapter: v.adapter === status.base_adapter || status.adapters.includes(v.adapter) ? v.adapter : status.base_adapter,
      voice: status.voices.includes(v.voice) ? v.voice : status.voices[0] ?? "",
      quality: status.quality.some(q => q.startsWith(v.quality)) ? v.quality : "Final",
      style: v.style in status.styles ? v.style : "Natural",
    }));
  }, [status]);

  const set = useCallback((p: Partial<Settings>) => setS(v => {
    const n = { ...v, ...p };
    try { localStorage.setItem(KEY, JSON.stringify(n)); } catch { /* ignore */ }
    return n;
  }), []);

  const value = useMemo(() => ({ status, error, errorStatus, refresh, conn, s, set }), [status, error, errorStatus, refresh, conn, s, set]);
  return <C.Provider value={value}>{children}</C.Provider>;
}

export function useApp() {
  const v = useContext(C);
  if (!v) throw new Error("useApp outside Provider");
  return v;
}

/** The request body fields every render endpoint shares. */
export function renderBody(s: Settings, status: Status | null) {
  const st = status?.styles[s.style];
  return {
    voice: s.voice, language: s.language, adapter: s.adapter || status?.base_adapter, quality: s.quality,
    speed: Math.round(s.speed * (st?.speed ?? 1) * 100) / 100 > 1.5 ? 1.5 : Math.round(s.speed * (st?.speed ?? 1) * 100) / 100,
    pause_scale: Math.round(s.pause * (st?.pause ?? 1) * 100) / 100, model: s.model || status?.auto, fallback: s.fallback, denoise: s.denoise,
  };
}

/** Only the advanced values the user changed that this backend still knows, with the right type; undefined if none. */
export function advancedBody(s: Settings, status: Status | null): AdvancedValues | undefined {
  const spec = status?.advanced;
  if (!spec) return undefined;
  const out: AdvancedValues = {};
  for (const [k, v] of Object.entries(s.advanced ?? {})) {
    const sp = spec[k];
    if (!sp || v === sp.default) continue;
    const isBool = sp.type === "bool" || typeof sp.default === "boolean";
    if (isBool ? typeof v !== "boolean" : typeof v !== "number" || !Number.isFinite(v) || (sp.type === "int" && !Number.isInteger(v))) continue;
    if (typeof v === "number" && ((sp.min != null && v < sp.min) || (sp.max != null && v > sp.max))) continue;
    out[k] = v;
  }
  return Object.keys(out).length ? out : undefined;
}
