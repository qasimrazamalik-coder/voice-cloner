"use client";
import { RefObject, useEffect, useRef } from "react";
import { TranscribeLanguage, TranscribeResult, upload } from "@/lib/api";
import { clock, useRecorder } from "@/lib/useRecorder";
import { useJob } from "@/lib/useJob";
import { LevelMeter, btn } from "./controls";
import { cx } from "./ui";

const CAP = 120;

/** Tap to dictate: records, sends the clip for transcription (kept in Captures as "dictation"), and types the text in at the cursor of the target textarea. */
export default function MicButton({ target, value, onChange, language = "Auto", label = "Dictate", className }: {
  target: RefObject<HTMLTextAreaElement | null>; value: string; onChange: (v: string) => void; language?: TranscribeLanguage; label?: string; className?: string;
}) {
  const job = useJob<TranscribeResult>();
  const caret = useRef<number | null>(null);
  const latest = useRef(value); latest.current = value;
  const rec = useRecorder(CAP, r => {
    const el = target.current; caret.current = el ? el.selectionEnd : null;
    const form = new FormData();
    form.append("file", r.blob, `dictation.${r.ext}`); form.append("language", language); form.append("source", "dictation"); form.append("save", "true");
    void job.start(() => upload("/api/transcribe", form));
  });

  useEffect(() => {
    const text = job.result?.text?.trim();
    if (!text) return;
    const cur = latest.current, el = target.current;
    const pos = Math.min(caret.current ?? cur.length, cur.length);
    const before = cur.slice(0, pos), after = cur.slice(pos);
    const lead = before && !/\s$/.test(before) ? " " : "", trail = after && !/^\s/.test(after) ? " " : "";
    const next = before + lead + text + trail + after, end = (before + lead + text).length;
    onChange(next);
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(end, end); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job.result]);

  const recording = rec.state === "recording", busy = job.running;
  const status = rec.state === "asking" ? "Waiting for microphone permission…" : recording ? `Recording ${clock(rec.elapsed)} of ${clock(CAP)}. Press again to stop.` : busy ? "Turning speech into text…" : job.result && !job.result.text.trim() ? "No speech was detected." : "";

  return (
    <div className={cx("flex flex-wrap items-center gap-3", className)}>
      <button type="button" onClick={recording ? rec.stop : () => void rec.start()} disabled={busy || rec.state === "asking"}
        aria-pressed={recording} aria-label={recording ? "Stop dictation" : label}
        className={btn(recording ? "danger" : "ghost", "gap-2")}>
        <span aria-hidden className={cx("size-2.5 rounded-full", recording ? "bg-bad" : "bg-mute")} />
        {recording ? `Stop ${clock(rec.elapsed)}` : busy ? "Transcribing…" : label}
      </button>
      {recording && <div className="w-28 sm:w-40"><LevelMeter level={rec.level} active /></div>}
      <span role="status" aria-live="polite" className="text-xs text-mute">{rec.capped ? "Reached the 2 minute dictation limit. " : ""}{status}</span>
      {(rec.error || job.error) && <p role="alert" className="basis-full rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">{rec.error ?? job.error}</p>}
    </div>
  );
}
