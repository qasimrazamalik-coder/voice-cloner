"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { cancelJob, JobEvent, listen } from "./api";
import { useT } from "./i18n";

export type JobState<R> = {
  running: boolean; jobId: string | null; cancelling: boolean; frac: number; desc: string; log: string; markdown: string; heard: string;
  error: string | null; result: R | null; train: { status: string; points: number[][] } | null;
};
const idle = <R,>(): JobState<R> => ({ running: false, jobId: null, cancelling: false, frac: 0, desc: "", log: "", markdown: "", heard: "", error: null, result: null, train: null });

/** Runs an API action that returns { job_id } and folds its event stream into React state. */
export function useJob<R = unknown>(onAudio?: (sr: number, pcm: string) => void) {
  const [state, setState] = useState<JobState<R>>(idle<R>());
  const stop = useRef<(() => void) | null>(null);
  const jobRef = useRef<string | null>(null);
  const audio = useRef(onAudio); audio.current = onAudio;
  const { t } = useT(); const tr = useRef(t); tr.current = t;
  useEffect(() => () => stop.current?.(), []);

  const start = useCallback(async (kick: () => Promise<{ job_id: string }>) => {
    stop.current?.();
    setState({ ...idle<R>(), running: true, desc: tr.current.common.queued });
    try {
      const { job_id } = await kick();
      jobRef.current = job_id; setState(s => ({ ...s, jobId: job_id }));
      stop.current = listen(job_id, (e: JobEvent) => {
        if (e.type === "audio") { audio.current?.(e.sr, e.pcm); return; }
        setState(s => {
          switch (e.type) {
            case "progress": return { ...s, frac: e.frac, desc: e.desc };
            case "log": return { ...s, log: e.text };
            case "markdown": return { ...s, markdown: e.text };
            case "heard": return { ...s, heard: e.text };
            case "train": return { ...s, log: e.log, desc: e.status, train: { status: e.status, points: e.points } };
            case "done": return { ...s, running: false, cancelling: false, frac: 1, result: (e.result ?? null) as R | null };
            case "error": return { ...s, running: false, cancelling: false, error: e.message === "Cancelled" ? tr.current.common.cancelled : e.message.startsWith("Lost connection to the API") ? tr.current.common.lostConnection : e.message };
            default: return s;
          }
        });
      });
    } catch (err) {
      setState(s => ({ ...s, running: false, error: err instanceof Error ? err.message : String(err) }));
    }
  }, []);

  const cancel = useCallback(async () => {
    const id = jobRef.current; if (!id) return;
    setState(s => ({ ...s, cancelling: true }));
    try { await cancelJob(id); } catch { /* the stream will report the outcome */ }
  }, []);

  const reset = useCallback(() => { stop.current?.(); setState(idle<R>()); }, []);
  return { ...state, start, reset, cancel };
}
