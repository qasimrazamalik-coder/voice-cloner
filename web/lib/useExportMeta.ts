"use client";
import { useCallback, useEffect, useState } from "react";
import { ExportMeta, get } from "./api";

const FALLBACK: ExportMeta = {
  formats: [{ id: "wav", label: "WAV", ext: "wav", mime: "audio/wav", lossy: false }, { id: "mp3", label: "MP3", ext: "mp3", mime: "audio/mpeg", lossy: true }],
  sample_rates: [], presets: [], effects: {},
};

/** Export formats, sample rates, effect presets and the effect parameter schema. Shared between menus on a page so they fetch once. */
let cache: Promise<ExportMeta> | null = null;
export function useExportMeta(active = true) {
  const [meta, setMeta] = useState<ExportMeta | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback((force = false) => {
    if (force || !cache) cache = get<ExportMeta>("/api/export/formats");
    cache.then(m => { setMeta(m); setError(null); }).catch(e => { cache = null; setError(e instanceof Error ? e.message : String(e)); });
  }, []);
  useEffect(() => { if (active) load(); }, [active, load]);
  return { meta, error, reload: () => load(true), fallback: FALLBACK };
}
