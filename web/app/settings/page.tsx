"use client";
import { useEffect, useState } from "react";
import { Bindings, DOCS_URL, apiBase, forgetBackend, get, getApiKey, pairLink, send, setApiBase, setApiKey } from "@/lib/api";
import { ConfirmButton, CopyButton, SmallButton, btn, tall } from "@/components/controls";
import { useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import { useT } from "@/lib/i18n";
import { Button, Card, ErrorBox, Field, Input, Select } from "@/components/ui";

type Metrics = { jobs: number; by_kind: Record<string, { jobs: number; failed: number; avg_seconds: number }>; badges: Record<string, number>; models: Record<string, number> };

const SNIPPETS: { id: string; code: string }[] = [
  { id: "desktop", code: `{\n  "mcpServers": {\n    "voice-cloner": {\n      "command": "python",\n      "args": ["-m", "voice_cloner", "mcp"]\n    }\n  }\n}` },
  { id: "code", code: "claude mcp add voice-cloner -- python -m voice_cloner mcp" },
  { id: "codex", code: `[mcp_servers.voice-cloner]\ncommand = "python"\nargs = ["-m", "voice_cloner", "mcp"]` },
  { id: "stdio", code: "python -m voice_cloner mcp" },
  { id: "agent", code: `python -m voice_cloner agent --model qwen2.5:7b "list my voices"` },
];

function Mcp() {
  const { t } = useT(); const x = t.settings;
  return (
    <Card title={x.mcpTitle} hint={x.mcpHint}>
      <p className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2.5 text-sm text-warn">{x.mcpWarn1}<code dir="ltr" className="rounded bg-raise px-1.5 py-0.5 text-text">python -m voice_cloner api</code>{x.mcpWarn2}</p>
      <ul className="mt-5 grid gap-5 lg:grid-cols-2">
        {SNIPPETS.map(sn => { const [title, where] = x.snippets[sn.id]; return (
          <li key={sn.id} className="min-w-0">
            <div className="flex items-center justify-between gap-3">
              <h3 className="text-sm font-medium">{title}</h3>
              <CopyButton text={sn.code} ariaLabel={x.copySnippet(title)} />
            </div>
            <p className="mt-0.5 text-xs text-mute">{where}</p>
            <pre tabIndex={0} dir="ltr" className="mt-2 overflow-x-auto rounded-lg border border-line bg-raise p-3 text-start font-mono text-xs leading-relaxed"><code>{sn.code}</code></pre>
          </li>
        ); })}
      </ul>
      <p className="mt-5 text-xs text-mute">{x.mcpFoot1}<code dir="ltr" className="rounded bg-raise px-1 py-0.5">python</code>{x.mcpFoot2}<code dir="ltr" className="rounded bg-raise px-1 py-0.5">which python</code>{x.mcpFoot3}<code dir="ltr" className="rounded bg-raise px-1 py-0.5">VOICE_CLONER_API</code>{x.mcpFoot4}<a href={`${DOCS_URL}/MCP.md`} target="_blank" rel="noreferrer noopener" className="text-accent underline">docs/MCP.md</a>.</p>
    </Card>
  );
}

function PairDevice() {
  const { t } = useT(); const x = t.settings;
  const [link, setLink] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const make = async () => { setBusy(true); setErr(null); try { setLink(await pairLink()); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); } };
  return (
    <div className="mt-6 space-y-2 border-t border-line pt-4" data-testid="pair-device">
      <h3 className="text-xs font-medium uppercase tracking-wider text-mute">{x.pairTitle}</h3>
      <p className="text-xs text-mute">{x.pairHint}</p>
      <SmallButton onClick={() => void make()} disabled={busy}>{busy ? x.pairMaking : x.pairBtn}</SmallButton>
      {link && <div className="space-y-1.5">
        <p className="text-xs font-medium text-mute">{x.pairLink}</p>
        <div className="flex min-w-0 items-start gap-2">
          <code dir="ltr" data-testid="pair-link" className="min-w-0 flex-1 break-all rounded-lg border border-line bg-raise px-3 py-2 font-mono text-xs">{link}</code>
          <CopyButton text={link} label={x.copyLink} />
        </div>
        <p className="text-xs text-warn">{x.pairNote}</p>
      </div>}
      <ErrorBox message={err} />
    </div>
  );
}

function BindingsCard() {
  const { status } = useApp();
  const { t } = useT(); const x = t.settings;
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
    <Card title={x.bindTitle} hint={x.bindHint}>
      {!map && !err && <p role="status" className="text-sm text-mute">{x.loadingBind}</p>}
      {map && rows.length === 0 && <p className="text-sm text-mute">{x.noBind}</p>}
      {rows.length > 0 && (
        <ul className="divide-y divide-line rounded-lg border border-line">
          {rows.map(([c, v]) => (
            <li key={c} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-3 py-1.5">
              <p className="min-w-0 text-sm"><bdi className="font-medium">{c}</bdi><span className="text-mute">{x.speaksAs}</span><bdi>{v}</bdi></p>
              <ConfirmButton label={x.remove} ariaLabel={x.removeBind(c)} confirmLabel={x.yesRemove} onConfirm={() => void run(() => send(`/api/bindings/${encodeURIComponent(c)}`, undefined, "DELETE"))} disabled={busy} />
            </li>
          ))}
        </ul>
      )}
      <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={e => { e.preventDefault(); void run(async () => { await send("/api/bindings", { client: client.trim(), voice }, "PUT"); setClient(""); }); }}>
        <div className="min-w-44 flex-1"><Field label={x.assistantName}><Input value={client} onChange={e => setClient(e.target.value)} placeholder={x.assistantPh} dir="ltr" maxLength={60} className={tall} /></Field></div>
        <div className="min-w-44 flex-1"><Field label={x.voice}><Select value={voice} onChange={e => setVoice(e.target.value)} disabled={!status?.voices.length} className={tall}>{status?.voices.map(v => <option key={v}>{v}</option>)}</Select></Field></div>
        <button type="submit" disabled={!client.trim() || !voice || busy} className={btn("accent")}>{x.addBind}</button>
      </form>
      {!status?.voices.length && <p className="mt-2 text-xs text-mute">{x.addVoiceFirst}</p>}
      <div className="mt-3"><ErrorBox message={err} /></div>
    </Card>
  );
}

export default function Settings() {
  const { status, s, refresh, errorStatus } = useApp();
  const [key, setKey] = useState("");
  const [showKey, setShowKey] = useState(false);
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
  const { t } = useT(); const x = t.settings;

  useEffect(() => { setKey(getApiKey()); }, []);
  useEffect(() => { get<Metrics>("/api/metrics").then(setMetrics).catch(() => setMetrics(null)); }, [status]);
  const saveKey = async () => { setApiKey(key); setKeyMsg(x.keySaved); await refresh(); };
  useEffect(() => { get<{ rules: string }>("/api/pronunciation").then(r => setRules(r.rules)).catch(e => setErr(String(e))); }, []);
  const save = async () => { try { setMsg((await send<{ message: string }>("/api/pronunciation", { rules }, "PUT")).message); setErr(null); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } };
  const preview = async () => { const q = new URLSearchParams({ text: probe, language: s.language }); try { setSpoken((await get<{ spoken: string }>(`/api/pronunciation/preview?${q}`)).spoken); setErr(null); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } };

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title={x.pronTitle} hint={x.pronHint}>
        <textarea value={rules} onChange={e => setRules(e.target.value)} rows={10} dir="auto" placeholder="Claude = کلاڈ" className="urdu w-full rounded-lg border border-line bg-raise p-3 font-mono text-sm" />
        <div className="mt-3 flex items-center gap-3"><Button onClick={() => void save()}>{x.saveRules}</Button>{msg && <span className="text-sm text-accent">{msg}</span>}</div>
        <div className="mt-4 space-y-2">
          <Input value={probe} onChange={e => setProbe(e.target.value)} dir="auto" aria-label={x.sample} />
          <Button variant="ghost" onClick={() => void preview()}>{x.previewSpoken}</Button>
          {spoken && <p dir="auto" className="urdu rounded-lg border border-line bg-raise p-3 text-sm">{spoken}</p>}
        </div>
        <div className="mt-3"><ErrorBox message={err} /></div>
      </Card>
      <Card title={x.sysTitle} hint={x.sysHint}>
        <p className="text-sm text-mute">{x.apiV(status?.version ?? "—")}</p>
        <p dir="auto" className="mt-1 text-sm">{status?.gpu.replace(/\*\*/g, "")}</p>
        <div className="mt-4"><Button variant="ghost" disabled={test.running} onClick={() => void test.start(() => send("/api/selftest"))}>{test.running ? x.testing : x.selftest}</Button></div>
        <div className="mt-3"><ErrorBox message={test.error} /></div>
        {test.result && <pre dir="auto" className="mt-3 whitespace-pre-wrap text-xs">{String(test.result)}</pre>}
        <div className="mt-6 space-y-2 border-t border-line pt-4">
          <Field label={x.address} hint={x.addressHint}>
            <Input value={base} onChange={e => setBase(e.target.value)} placeholder="http://127.0.0.1:8000" dir="ltr" />
          </Field>
          <div className="flex items-center gap-3"><Button variant="ghost" onClick={() => { setApiBase(base); window.location.reload(); }}>{x.saveAddress}</Button><span className="text-xs text-mute">{x.reloads}</span></div>
        </div>
        <div className="mt-6 space-y-2 border-t border-line pt-4">
          <div className="flex items-end gap-2">
            <div className="min-w-0 flex-1">
              <Field label={x.key}>
                <Input type={showKey ? "text" : "password"} autoComplete="off" spellCheck={false} dir="ltr" value={key} onChange={e => { setKey(e.target.value); setKeyMsg(null); }} className="font-mono" />
              </Field>
            </div>
            <SmallButton onClick={() => setShowKey(v => !v)} aria-pressed={showKey} aria-label={showKey ? x.hideKeyAria : x.showKeyAria}>{showKey ? x.hideKey : x.showKey}</SmallButton>
          </div>
          <p className="text-[11px] text-mute/80">{x.keyHint}</p>
          <div className="flex items-center gap-3"><Button variant="ghost" onClick={() => void saveKey()}>{x.saveKey}</Button>{keyMsg && <span className="text-sm text-accent">{keyMsg}</span>}</div>
          {errorStatus === 401 && <p className="text-xs text-warn">{x.keyRejected}</p>}
          {errorStatus === 429 && <p className="text-xs text-warn">{x.keyLocked}</p>}
        </div>
        <PairDevice />
        <div className="mt-6 space-y-2 border-t border-line pt-4" data-testid="forget-backend">
          <ConfirmButton label={x.forget} confirmLabel={x.forgetYes} onConfirm={() => { forgetBackend(); window.location.reload(); }} />
          <p className="text-xs text-mute">{x.forgetHint}</p>
        </div>
        {metrics && metrics.jobs > 0 && (
          <div className="mt-6 border-t border-line pt-4" data-testid="metrics">
            <h3 className="text-xs font-medium uppercase tracking-wider text-mute">{x.usage}</h3>
            <p className="mt-2 text-sm">{x.usageLine(metrics.jobs, metrics.badges["🟢"] ?? 0, metrics.badges["🟡"] ?? 0, metrics.badges["🔴"] ?? 0)}</p>
            <ul className="mt-2 space-y-0.5 text-xs text-mute">
              {Object.entries(metrics.by_kind).map(([k, v]) => <li key={k}>{x.kindLine(k, v.jobs, v.avg_seconds, v.failed)}</li>)}
            </ul>
          </div>
        )}
        <p className="mt-6 text-xs text-mute">{x.models(status?.models.map(m => m.label).join(" · ") ?? "")}</p>
      </Card>
      <div className="space-y-6 lg:col-span-2"><Mcp /><BindingsCard /></div>
    </div>
  );
}
