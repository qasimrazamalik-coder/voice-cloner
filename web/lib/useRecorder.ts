"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { DICTS, Dict, useT } from "./i18n";

export type RecState = "idle" | "asking" | "recording";
export type Recording = { blob: Blob; seconds: number; ext: string };

/** Says in plain words what went wrong with the microphone and what to do about it. */
export function micErrorMessage(e: unknown, r: Dict["recorder"] = DICTS.en.recorder): string {
  const name = e instanceof DOMException ? e.name : "";
  if (typeof window !== "undefined" && !window.isSecureContext) return r.insecure;
  if (typeof navigator !== "undefined" && !navigator.mediaDevices?.getUserMedia) return r.unsupported;
  if (typeof MediaRecorder === "undefined") return r.unsupported;
  if (name === "NotAllowedError" || name === "SecurityError") return r.blocked;
  if (name === "NotFoundError" || name === "OverconstrainedError") return r.notFound;
  if (name === "NotReadableError" || name === "AbortError") return r.busy;
  return e instanceof Error && e.message ? r.failedWith(e.message) : r.failed;
}

const pickMime = () => ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"].find(t => typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported?.(t)) ?? "";
const extFor = (mime: string) => (mime.includes("mp4") ? "m4a" : mime.includes("ogg") ? "ogg" : "webm");

/** Microphone recording with a level reading, an elapsed timer and a hard time cap. */
export function useRecorder(capSeconds: number, onFinish: (r: Recording) => void) {
  const [state, setState] = useState<RecState>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [level, setLevel] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [capped, setCapped] = useState(false);
  const { t } = useT(); const tr = useRef(t); tr.current = t;
  const rec = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const actx = useRef<AudioContext | null>(null);
  const chunks = useRef<Blob[]>([]);
  const t0 = useRef(0);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const finish = useRef(onFinish); finish.current = onFinish;
  const cancelled = useRef(false);

  const cleanup = useCallback(() => {
    if (timer.current) clearInterval(timer.current); timer.current = null;
    stream.current?.getTracks().forEach(t => t.stop()); stream.current = null;
    void actx.current?.close().catch(() => undefined); actx.current = null;
    setLevel(0);
  }, []);

  const stop = useCallback(() => { if (rec.current && rec.current.state !== "inactive") rec.current.stop(); }, []);
  const cancel = useCallback(() => { cancelled.current = true; stop(); }, [stop]);
  useEffect(() => () => { cancelled.current = true; if (rec.current && rec.current.state !== "inactive") rec.current.stop(); cleanup(); }, [cleanup]);

  const start = useCallback(async () => {
    setError(null); setCapped(false); setElapsed(0); cancelled.current = false;
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined" || !window.isSecureContext) { setError(micErrorMessage(null, tr.current.recorder)); return; }
    setState("asking");
    try {
      const ms = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: false, autoGainControl: false } });
      stream.current = ms;
      const mime = pickMime();
      const mr = new MediaRecorder(ms, mime ? { mimeType: mime } : undefined);
      chunks.current = [];
      mr.ondataavailable = e => { if (e.data.size) chunks.current.push(e.data); };
      mr.onstop = () => {
        const seconds = (Date.now() - t0.current) / 1000;
        const type = mr.mimeType || mime || "audio/webm";
        const blob = new Blob(chunks.current, { type });
        cleanup(); setState("idle");
        if (!cancelled.current && blob.size > 0) finish.current({ blob, seconds, ext: extFor(type) });
      };
      rec.current = mr;
      const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new Ctx(); actx.current = ctx;
      const an = ctx.createAnalyser(); an.fftSize = 1024;
      ctx.createMediaStreamSource(ms).connect(an);
      const buf = new Uint8Array(an.fftSize);
      t0.current = Date.now();
      mr.start(1000);
      setState("recording");
      timer.current = setInterval(() => {
        const s = (Date.now() - t0.current) / 1000;
        setElapsed(s);
        an.getByteTimeDomainData(buf);
        let peak = 0; for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
        setLevel(Math.min(1, peak / 90));
        if (s >= capSeconds) { setCapped(true); stop(); }
      }, 80);
    } catch (e) {
      cleanup(); setState("idle"); setError(micErrorMessage(e, tr.current.recorder));
    }
  }, [capSeconds, cleanup, stop]);

  return { state, elapsed, level, error, capped, start, stop, cancel, clearError: () => setError(null) };
}

export const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
