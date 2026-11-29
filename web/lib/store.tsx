"use client";
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { get, Status } from "./api";

export type Settings = {
  voice: string; language: "Urdu" | "English"; model: string; adapter: string; fallback: boolean;
  quality: string; style: string; speed: number; pause: number; denoise: boolean;
};
const DEFAULTS: Settings = {
  voice: "", language: "Urdu", model: "", adapter: "", fallback: true, quality: "Final", style: "Natural", speed: 1, pause: 1, denoise: true,
};
const KEY = "voice-cloner.settings.v1";

type Ctx = {
  status: Status | null; error: string | null; refresh: () => Promise<void>;
  s: Settings; set: (p: Partial<Settings>) => void;
};
const C = createContext<Ctx | null>(null);

export function Provider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [s, setS] = useState<Settings>(DEFAULTS);

  useEffect(() => {
    try { const raw = localStorage.getItem(KEY); if (raw) setS(v => ({ ...v, ...JSON.parse(raw) })); } catch { /* private mode */ }
  }, []);

  const refresh = useCallback(async () => {
    try { setStatus(await get<Status>("/api/status")); setError(null); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);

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

  const value = useMemo(() => ({ status, error, refresh, s, set }), [status, error, refresh, s, set]);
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
