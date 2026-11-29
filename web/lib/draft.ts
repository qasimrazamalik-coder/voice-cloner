"use client";
import { useCallback, useEffect, useRef, useState } from "react";

const KEY = "voice-cloner.draft.v1";
type Draft = { text: string; savedAt: number };

/** Keeps the script in localStorage as you type (after a short pause), so a closed tab or crash loses nothing. */
export function useDraft(text: string, setText: (t: string) => void) {
  const [saved, setSaved] = useState<Draft | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    try { const raw = localStorage.getItem(KEY); if (raw) { const d = JSON.parse(raw) as Draft; if (d.text?.trim()) setSaved(d); } } catch { /* private mode */ }
  }, []);

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    if (!text.trim()) return;
    timer.current = setTimeout(() => {
      const d = { text, savedAt: Date.now() };
      try { localStorage.setItem(KEY, JSON.stringify(d)); setSaved(d); } catch { /* ignore */ }
    }, 800);
    return () => { if (timer.current) clearTimeout(timer.current); };
  }, [text]);

  const restore = useCallback(() => { if (saved) setText(saved.text); }, [saved, setText]);
  const discard = useCallback(() => { try { localStorage.removeItem(KEY); } catch { /* ignore */ } setSaved(null); }, []);
  return { saved, restore, discard, canRestore: !!saved && saved.text !== text };
}
