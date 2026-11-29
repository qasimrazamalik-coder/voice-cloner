"use client";
import { useEffect, useState } from "react";
import { get, getApiKey, send, setApiKey } from "@/lib/api";
import { useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import { Button, Card, ErrorBox, Field, Input } from "@/components/ui";

type Metrics = { jobs: number; by_kind: Record<string, { jobs: number; failed: number; avg_seconds: number }>; badges: Record<string, number>; models: Record<string, number> };

export default function Settings() {
  const { status, s, refresh, error: apiError } = useApp();
  const [key, setKey] = useState("");
  const [keyMsg, setKeyMsg] = useState<string | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [rules, setRules] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [probe, setProbe] = useState("Claude 3 بجے ملے گا");
  const [spoken, setSpoken] = useState("");
  const test = useJob<string>();

  useEffect(() => { setKey(getApiKey()); }, []);
  useEffect(() => { get<Metrics>("/api/metrics").then(setMetrics).catch(() => setMetrics(null)); }, [status]);
  const saveKey = async () => { setApiKey(key); setKeyMsg("Saved in this browser."); await refresh(); };
  useEffect(() => { get<{ rules: string }>("/api/pronunciation").then(r => setRules(r.rules)).catch(e => setErr(String(e))); }, []);
  const save = async () => { try { setMsg((await send<{ message: string }>("/api/pronunciation", { rules }, "PUT")).message); setErr(null); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } };
  const preview = async () => { const q = new URLSearchParams({ text: probe, language: s.language }); setSpoken((await get<{ spoken: string }>(`/api/pronunciation/preview?${q}`)).spoken); };

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title="Pronunciation rules" hint="One per line: written = how it should be spoken. Names and English words in Urdu text are the usual candidates. Applied to every render.">
        <textarea value={rules} onChange={e => setRules(e.target.value)} rows={10} dir="auto" placeholder="Claude = کلاڈ" className="urdu w-full rounded-lg border border-line bg-raise p-3 font-mono text-sm" />
        <div className="mt-3 flex items-center gap-3"><Button onClick={() => void save()}>Save rules</Button>{msg && <span className="text-sm text-accent">{msg}</span>}</div>
        <div className="mt-4 space-y-2">
          <Input value={probe} onChange={e => setProbe(e.target.value)} dir="auto" aria-label="Sample text" />
          <Button variant="ghost" onClick={() => void preview()}>Preview how it will be spoken</Button>
          {spoken && <p dir="auto" className="urdu rounded-lg border border-line bg-raise p-3 text-sm">{spoken}</p>}
        </div>
        <div className="mt-3"><ErrorBox message={err} /></div>
      </Card>
      <Card title="System" hint="Runs a quick end-to-end check of the GPU, models and accuracy judging.">
        <p className="text-sm text-mute">API v{status?.version ?? "—"}</p>
        <p className="mt-1 text-sm">{status?.gpu.replace(/\*\*/g, "")}</p>
        <div className="mt-4"><Button variant="ghost" disabled={test.running} onClick={() => void test.start(() => send("/api/selftest"))}>{test.running ? "Testing…" : "Run self-test"}</Button></div>
        <div className="mt-3"><ErrorBox message={test.error} /></div>
        {test.result && <pre className="mt-3 whitespace-pre-wrap text-xs">{String(test.result)}</pre>}
        <div className="mt-6 space-y-2 border-t border-line pt-4">
          <Field label="API key" hint="Only needed if the API was started with VOICE_CLONER_API_KEY. Stored in this browser; sent as a header and, for audio and downloads, in the URL.">
            <Input type="password" autoComplete="off" value={key} onChange={e => { setKey(e.target.value); setKeyMsg(null); }} />
          </Field>
          <div className="flex items-center gap-3"><Button variant="ghost" onClick={() => void saveKey()}>Save key</Button>{keyMsg && <span className="text-sm text-accent">{keyMsg}</span>}</div>
          {apiError?.startsWith("401") && <p className="text-xs text-warn">The API rejected the request — enter the key it was started with.</p>}
        </div>
        {metrics && metrics.jobs > 0 && (
          <div className="mt-6 border-t border-line pt-4" data-testid="metrics">
            <h3 className="text-xs font-medium uppercase tracking-wider text-mute">Usage on this server</h3>
            <p className="mt-2 text-sm">{metrics.jobs} jobs · {metrics.badges["🟢"] ?? 0} strong · {metrics.badges["🟡"] ?? 0} fair · {metrics.badges["🔴"] ?? 0} weak parts</p>
            <ul className="mt-2 space-y-0.5 text-xs text-mute">
              {Object.entries(metrics.by_kind).map(([k, v]) => <li key={k}>{k}: {v.jobs} run{v.jobs === 1 ? "" : "s"}, avg {v.avg_seconds}s{v.failed ? `, ${v.failed} failed` : ""}</li>)}
            </ul>
          </div>
        )}
        <p className="mt-6 text-xs text-mute">Models available: {status?.models.map(m => m.label).join(" · ")}</p>
      </Card>
    </div>
  );
}
