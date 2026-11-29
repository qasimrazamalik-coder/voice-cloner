"use client";
import { useEffect, useRef, useState } from "react";
import { get, upload } from "@/lib/api";
import { AssetAudio, AssetLink } from "@/components/Asset";
import { Check, Consent, btn } from "@/components/controls";
import { useApp } from "@/lib/store";
import { show, useT } from "@/lib/i18n";
import { useJob } from "@/lib/useJob";
import { Button, Card, ErrorBox, Field, Input, Select, Toggle, Progress } from "@/components/ui";

type VoiceDetail = { name: string; text: string; quality: string; audio: string };
type VoiceItem = { name: string; consent?: boolean };

/** Names of saved voices with no consent on record. The backend sends `consent: {name: bool}` next to `voices`
 *  (also accepted: `items: [{name, consent}]` or objects in `voices`); a voice without `consent: true` is a legacy one.
 *  A plain name list (older backends) says nothing, so nothing is flagged. */
function legacyVoices(r: { voices?: unknown[]; items?: unknown[]; consent?: unknown }): Set<string> {
  if (r.consent && typeof r.consent === "object" && !Array.isArray(r.consent))
    return new Set(Object.entries(r.consent as Record<string, unknown>).filter(([, v]) => v !== true).map(([n]) => n));
  const list = (Array.isArray(r.items) ? r.items : Array.isArray(r.voices) ? r.voices : []) as unknown[];
  return new Set(list.filter((v): v is VoiceItem => !!v && typeof v === "object" && typeof (v as VoiceItem).name === "string")
    .filter(v => v.consent !== true).map(v => v.name));
}

export default function Voices() {
  const { status, s, set, refresh } = useApp();
  const { t } = useT(); const x = t.voices;
  const [name, setName] = useState("");
  const [lang, setLang] = useState("Urdu");
  const [text, setText] = useState("");
  const [denoise, setDenoise] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [impConsent, setImpConsent] = useState(false);
  const [legacy, setLegacy] = useState<Set<string>>(new Set());
  const [report, setReport] = useState("");
  const [detail, setDetail] = useState<VoiceDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const save = useJob<{ message: string }>();
  const [zip, setZip] = useState<File | null>(null);
  const [overwrite, setOverwrite] = useState(false);
  const [importing, setImporting] = useState(false);
  const [impErr, setImpErr] = useState<string | null>(null);
  const [impOk, setImpOk] = useState<string | null>(null);
  const zipIn = useRef<HTMLInputElement>(null);
  const importProfile = async () => {
    if (!zip || !impConsent) return;
    setImporting(true); setImpErr(null); setImpOk(null);
    const form = new FormData(); form.append("file", zip); form.append("overwrite", String(overwrite)); form.append("consent", "true");
    try {
      const r = await upload<{ name: string; voices: string[] }>("/api/voices/import", form);
      setImpOk(x.imported(r.name)); setZip(null); setImpConsent(false); if (zipIn.current) zipIn.current.value = "";
      await refresh(); set({ voice: r.name });
    } catch (e) { setImpErr(e instanceof Error ? e.message : String(e)); } finally { setImporting(false); }
  };

  useEffect(() => { if (save.result) { void refresh(); setConsent(false); } }, [save.result, refresh]);
  useEffect(() => { get<{ voices?: unknown[]; items?: unknown[]; consent?: unknown }>("/api/voices").then(r => setLegacy(legacyVoices(r))).catch(() => setLegacy(new Set())); }, [status?.voices]);
  useEffect(() => {
    if (!s.voice) { setDetail(null); return; }
    get<VoiceDetail>(`/api/voices/${encodeURIComponent(s.voice)}`).then(setDetail).catch(() => setDetail(null));
  }, [s.voice, save.result]);

  const analyze = async (f: File) => {
    setFile(f); setReport(""); setErr(null);
    const form = new FormData(); form.append("file", f);
    try { setReport((await upload<{ report: string }>("/api/reference/analyze", form)).report); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };
  const submit = () => {
    if (!file || !consent) return;
    const form = new FormData();
    form.append("name", name); form.append("language", lang); form.append("ref_text", text); form.append("denoise", String(denoise)); form.append("consent", "true"); form.append("file", file);
    void save.start(() => upload("/api/voices", form));
  };

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title={x.add} hint={x.addHint}>
        <div className="space-y-4">
          <Field label={x.name}><Input value={name} onChange={e => setName(e.target.value)} placeholder={x.namePh} dir="auto" /></Field>
          <Field label={x.clipLang}>
            <Select value={lang} onChange={e => setLang(e.target.value)}>{(status?.languages ?? ["Urdu", "English"]).map(l => <option key={l} value={l}>{show(t.lang, l)}</option>)}</Select>
          </Field>
          <Field label={x.recording}><input type="file" accept="audio/*,video/*" onChange={e => e.target.files?.[0] && void analyze(e.target.files[0])} className="block w-full text-sm text-mute file:me-3 file:rounded-lg file:border-0 file:bg-raise file:px-3 file:py-2 file:text-text" /></Field>
          {report && <pre dir="auto" className="whitespace-pre-wrap rounded-lg border border-line bg-raise p-3 text-xs leading-relaxed">{report}</pre>}
          <Field label={x.said}>
            <textarea value={text} onChange={e => setText(e.target.value)} rows={3} dir={lang === "Urdu" ? "rtl" : "ltr"} className={`w-full rounded-lg border border-line bg-raise p-3 text-sm ${lang === "Urdu" ? "urdu" : ""}`} />
          </Field>
          <Toggle checked={denoise} onChange={setDenoise} label={x.clean} />
          <Consent checked={consent} onChange={setConsent} />
          <Button onClick={submit} disabled={!file || !name.trim() || !consent || save.running}>{save.running ? x.saving : x.save}</Button>
          <Progress frac={save.frac} desc={save.desc} running={save.running} onCancel={save.cancel} cancelling={save.cancelling} />
          <ErrorBox message={err ?? save.error} />
          {save.result && <p className="text-sm text-accent">{save.result.message}</p>}
        </div>
      </Card>

      <div className="space-y-6">
      <Card title={x.library} hint={x.libraryHint}>
        {!status?.voices.length && <p className="text-sm text-mute">{x.none}</p>}
        <ul className="space-y-2">
          {status?.voices.map(v => (
            <li key={v}>
              <button onClick={() => set({ voice: v })} aria-pressed={s.voice === v}
                className={`flex w-full flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-start text-sm transition ${s.voice === v ? "border-accent bg-accent-dim/30" : "border-line bg-raise hover:border-mute"}`}>
                <bdi>{v}</bdi>
                {legacy.has(v) && <span data-testid="no-consent" title={x.noConsentTip} className="rounded-full border border-warn/40 bg-warn/10 px-2 py-0.5 text-[11px] text-warn">{x.noConsent}<span className="sr-only">: {x.noConsentTip}</span></span>}
              </button>
            </li>
          ))}
        </ul>
        {detail && (
          <div className="mt-5 space-y-3">
            <AssetAudio controls className="w-full" path={detail.audio} />
            <AssetLink path={`/api/voices/${encodeURIComponent(detail.name)}/export`} download className={btn("ghost")}>{x.export}</AssetLink>
            {detail.text && <p dir="auto" className="urdu text-sm text-mute">“{detail.text}”</p>}
            <pre dir="auto" className="whitespace-pre-wrap rounded-lg border border-line bg-raise p-3 text-xs">{detail.quality}</pre>
          </div>
        )}
      </Card>
      <Card title={x.import} hint={x.importHint}>
        <div className="space-y-3">
          <Field label={x.file}>
            <input ref={zipIn} type="file" accept=".zip,application/zip" onChange={e => { setZip(e.target.files?.[0] ?? null); setImpErr(null); setImpOk(null); }} className="block w-full text-sm text-mute file:me-3 file:min-h-11 file:rounded-lg file:border-0 file:bg-raise file:px-3 file:py-2 file:text-text sm:file:min-h-9" />
          </Field>
          <Check checked={overwrite} onChange={setOverwrite} label={x.replace} />
          <Consent checked={impConsent} onChange={setImpConsent} />
          <button type="button" onClick={() => void importProfile()} disabled={!zip || !impConsent || importing} className={btn("accent")}>{importing ? x.importing : x.importBtn}</button>
          <ErrorBox message={impErr} />
          {impOk && <p role="status" className="text-sm text-accent">{impOk}</p>}
        </div>
      </Card>
      </div>
    </div>
  );
}
