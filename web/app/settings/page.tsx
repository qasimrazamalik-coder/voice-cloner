"use client";
import { useEffect, useState } from "react";
import { Bindings, DOCS_URL, apiBase, get, getApiKey, send, setApiBase, setApiKey } from "@/lib/api";
import { ConfirmButton, CopyButton, btn, tall } from "@/components/controls";
import { useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import { Button, Card, ErrorBox, Field, Input, Select } from "@/components/ui";

type Metrics = { jobs: number; by_kind: Record<string, { jobs: number; failed: number; avg_seconds: number }>; badges: Record<string, number>; models: Record<string, number> };

const SNIPPETS: { id: string; title: string; where: string; code: string }[] = [
  { id: "desktop", title: "Claude Desktop", where: "Add to claude_desktop_config.json, then restart Claude Desktop.",
    code: `{\n  "mcpServers": {\n    "voice-cloner": {\n      "command": "python",\n      "args": ["-m", "voice_cloner", "mcp"]\n    }\n  }\n}` },
  { id: "code", title: "Claude Code", where: "Run once in a terminal.", code: "claude mcp add voice-cloner -- python -m voice_cloner mcp" },
  { id: "codex", title: "Codex", where: "Add to ~/.codex/config.toml.", code: `[mcp_servers.voice-cloner]\ncommand = "python"\nargs = ["-m", "voice_cloner", "mcp"]` },
  { id: "stdio", title: "Any other assistant (stdio)", where: "For Cursor, Gemini CLI and anything that starts an MCP server from a command.", code: "python -m voice_cloner mcp" },
  { id: "agent", title: "Local model agent", where: "Lets a model on your own machine (Ollama or any OpenAI-compatible server) use the same tools.", code: `python -m voice_cloner agent --model qwen2.5:7b "list my voices"` },
];

function Mcp() {
  return (
    <Card title="Connect an AI assistant (MCP)" hint="Let Claude, Codex or a local model clone voices and speak through this app. Copy the snippet for your tool.">
      <p className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2.5 text-sm text-warn">The API has to be running first (<code className="rounded bg-raise px-1.5 py-0.5 text-text">python -m voice_cloner api</code>). The assistant connects to it; it doesn’t start it for you.</p>
      <ul className="mt-5 grid gap-5 lg:grid-cols-2">
        {SNIPPETS.map(x => (
          <li key={x.id} className="min-w-0">
            <div className="flex items-center justify-between gap-3">
              <h3 className="text-sm font-medium">{x.title}</h3>
              <CopyButton text={x.code} label="Copy" ariaLabel={`Copy ${x.title} snippet`} />
            </div>
            <p className="mt-0.5 text-xs text-mute">{x.where}</p>
            <pre tabIndex={0} dir="ltr" className="mt-2 overflow-x-auto rounded-lg border border-line bg-raise p-3 font-mono text-xs leading-relaxed"><code>{x.code}</code></pre>
          </li>
        ))}
      </ul>
      <p className="mt-5 text-xs text-mute">If your assistant can’t find <code className="rounded bg-raise px-1 py-0.5">python</code>, use its full path (for example the one printed by <code className="rounded bg-raise px-1 py-0.5">which python</code>). If the API isn’t on 127.0.0.1:8000, set <code className="rounded bg-raise px-1 py-0.5">VOICE_CLONER_API</code> to its address for the command. More options in <a href={`${DOCS_URL}/MCP.md`} target="_blank" rel="noreferrer" className="text-accent underline">docs/MCP.md</a>.</p>
    </Card>
  );
}

function BindingsCard() {
  const { status } = useApp();
  const [map, setMap] = useState<Record<string, string> | null>(null);
  const [client, setClient] = useState("");
  const [voice, setVoice] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => get<Bindings>("/api/bindings").then(r => { setMap(r.bindings); setErr(null); }).catch(e => setErr(e instanceof Error ? e.message : String(e)));
  useEffect(() => { void load(); }, []);
  useEffect(() => { if (!voice && status?.voices.length) setVoice(status.voices[0]); }, [status, voice]);
  const run = async (fn: () => Promise<unknown>) => { setBusy(true); setErr(null); try { await fn(); await load(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); } };
  const rows = Object.entries(map ?? {});
  return (
    <Card title="Agent voice bindings" hint="Choose which voice each assistant speaks with. An assistant that names itself (for example claude-code) gets its bound voice when it doesn’t ask for one; anything unbound uses your first voice.">
      {!map && !err && <p role="status" className="text-sm text-mute">Loading bindings…</p>}
      {map && rows.length === 0 && <p className="text-sm text-mute">No bindings yet. Add one below.</p>}
      {rows.length > 0 && (
        <ul className="divide-y divide-line rounded-lg border border-line">
          {rows.map(([c, v]) => (
            <li key={c} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-3 py-1.5">
              <p className="min-w-0 text-sm"><span className="font-medium">{c}</span><span className="text-mute"> speaks as </span><span dir="auto">{v}</span></p>
              <ConfirmButton label="Remove" ariaLabel={`Remove binding for ${c}`} confirmLabel="Yes, remove" onConfirm={() => void run(() => send(`/api/bindings/${encodeURIComponent(c)}`, undefined, "DELETE"))} disabled={busy} />
            </li>
          ))}
        </ul>
      )}
      <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={e => { e.preventDefault(); void run(async () => { await send("/api/bindings", { client: client.trim(), voice }, "PUT"); setClient(""); }); }}>
        <div className="min-w-44 flex-1"><Field label="Assistant name"><Input value={client} onChange={e => setClient(e.target.value)} placeholder="e.g. claude-code" maxLength={60} className={tall} /></Field></div>
        <div className="min-w-44 flex-1"><Field label="Voice"><Select value={voice} onChange={e => setVoice(e.target.value)} disabled={!status?.voices.length} className={tall}>{status?.voices.map(v => <option key={v}>{v}</option>)}</Select></Field></div>
        <button type="submit" disabled={!client.trim() || !voice || busy} className={btn("accent")}>Add binding</button>
      </form>
      {!status?.voices.length && <p className="mt-2 text-xs text-mute">Add a voice on the Voices page first.</p>}
      <div className="mt-3"><ErrorBox message={err} /></div>
    </Card>
  );
}

export default function Settings() {
  const { status, s, refresh, error: apiError } = useApp();
  const [key, setKey] = useState("");
  const [keyMsg, setKeyMsg] = useState<string | null>(null);
  const [base, setBase] = useState("");
  useEffect(() => setBase(apiBase()), []);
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
          <Field label="Backend address" hint="Where the API runs. Use this on a hosted studio: start the backend with `python -m voice_cloner up` and paste its address here (or open the link it prints). Stored in this browser only.">
            <Input value={base} onChange={e => setBase(e.target.value)} placeholder="http://127.0.0.1:8000" />
          </Field>
          <div className="flex items-center gap-3"><Button variant="ghost" onClick={() => { setApiBase(base); window.location.reload(); }}>Save address</Button><span className="text-xs text-mute">Reloads the page.</span></div>
        </div>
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
      <div className="space-y-6 lg:col-span-2"><Mcp /><BindingsCard /></div>
    </div>
  );
}
