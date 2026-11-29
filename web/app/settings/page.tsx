"use client";
import { useEffect, useState } from "react";
import { get, send } from "@/lib/api";
import { useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import { Button, Card, ErrorBox, Input } from "@/components/ui";

export default function Settings() {
  const { status, s } = useApp();
  const [rules, setRules] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [probe, setProbe] = useState("Claude 3 بجے ملے گا");
  const [spoken, setSpoken] = useState("");
  const test = useJob<string>();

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
        <p className="mt-6 text-xs text-mute">Models available: {status?.models.map(m => m.label).join(" · ")}</p>
      </Card>
    </div>
  );
}
