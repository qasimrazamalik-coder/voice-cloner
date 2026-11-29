"use client";
import { useEffect, useRef, useState } from "react";
import { asset, get, upload } from "@/lib/api";
import { Check, btn } from "@/components/controls";
import { useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import { Button, Card, ErrorBox, Field, Input, Select, Toggle, Progress } from "@/components/ui";

type VoiceDetail = { name: string; text: string; quality: string; audio: string };

export default function Voices() {
  const { status, s, set, refresh } = useApp();
  const [name, setName] = useState("");
  const [lang, setLang] = useState("Urdu");
  const [text, setText] = useState("");
  const [denoise, setDenoise] = useState(true);
  const [file, setFile] = useState<File | null>(null);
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
    if (!zip) return;
    setImporting(true); setImpErr(null); setImpOk(null);
    const form = new FormData(); form.append("file", zip); form.append("overwrite", String(overwrite));
    try {
      const r = await upload<{ name: string; voices: string[] }>("/api/voices/import", form);
      setImpOk(`Imported “${r.name}”. It is in your library now.`); setZip(null); if (zipIn.current) zipIn.current.value = "";
      await refresh(); set({ voice: r.name });
    } catch (e) { setImpErr(e instanceof Error ? e.message : String(e)); } finally { setImporting(false); }
  };

  useEffect(() => { if (save.result) void refresh(); }, [save.result, refresh]);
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
    if (!file) return;
    const form = new FormData();
    form.append("name", name); form.append("language", lang); form.append("ref_text", text); form.append("denoise", String(denoise)); form.append("file", file);
    void save.start(() => upload("/api/voices", form));
  };

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title="Add a voice" hint="Best result: 8–20 seconds of one speaker, quiet room, no music. Type exactly what is said to improve accuracy.">
        <div className="space-y-4">
          <Field label="Name"><Input value={name} onChange={e => setName(e.target.value)} placeholder="e.g. ali-narrator" /></Field>
          <Field label="Language of the clip">
            <Select value={lang} onChange={e => setLang(e.target.value)}>{(status?.languages ?? ["Urdu", "English"]).map(l => <option key={l}>{l}</option>)}</Select>
          </Field>
          <Field label="Recording"><input type="file" accept="audio/*,video/*" onChange={e => e.target.files?.[0] && void analyze(e.target.files[0])} className="block w-full text-sm text-mute file:mr-3 file:rounded-lg file:border-0 file:bg-raise file:px-3 file:py-2 file:text-text" /></Field>
          {report && <pre className="whitespace-pre-wrap rounded-lg border border-line bg-raise p-3 text-xs leading-relaxed">{report}</pre>}
          <Field label="What is said in the clip (optional)">
            <textarea value={text} onChange={e => setText(e.target.value)} rows={3} dir={lang === "Urdu" ? "rtl" : "ltr"} className={`w-full rounded-lg border border-line bg-raise p-3 text-sm ${lang === "Urdu" ? "urdu" : ""}`} />
          </Field>
          <Toggle checked={denoise} onChange={setDenoise} label="Clean noise before saving" />
          <Button onClick={submit} disabled={!file || !name.trim() || save.running}>{save.running ? "Saving…" : "Save voice"}</Button>
          <Progress frac={save.frac} desc={save.desc} running={save.running} onCancel={save.cancel} cancelling={save.cancelling} />
          <ErrorBox message={err ?? save.error} />
          {save.result && <p className="text-sm text-accent">{save.result.message}</p>}
        </div>
      </Card>

      <div className="space-y-6">
      <Card title="Voice library" hint="The selected voice is used across Studio and Live.">
        {!status?.voices.length && <p className="text-sm text-mute">No voices yet. Add one on the left, or train one on the Train page.</p>}
        <ul className="space-y-2">
          {status?.voices.map(v => (
            <li key={v}>
              <button onClick={() => set({ voice: v })} aria-pressed={s.voice === v}
                className={`w-full rounded-lg border px-3 py-2 text-left text-sm transition ${s.voice === v ? "border-accent bg-accent-dim/30" : "border-line bg-raise hover:border-mute"}`}>{v}</button>
            </li>
          ))}
        </ul>
        {detail && (
          <div className="mt-5 space-y-3">
            <audio controls className="w-full" src={asset(detail.audio)} />
            <a href={asset(`/api/voices/${encodeURIComponent(detail.name)}/export`)} download className={btn("ghost")}>Export profile</a>
            {detail.text && <p dir="auto" className="urdu text-sm text-mute">“{detail.text}”</p>}
            <pre className="whitespace-pre-wrap rounded-lg border border-line bg-raise p-3 text-xs">{detail.quality}</pre>
          </div>
        )}
      </Card>
      <Card title="Import a voice profile" hint="Use a .zip made by Export profile, on this computer or another. It adds the voice with its reference clip and transcript.">
        <div className="space-y-3">
          <Field label="Profile file (.zip)">
            <input ref={zipIn} type="file" accept=".zip,application/zip" onChange={e => { setZip(e.target.files?.[0] ?? null); setImpErr(null); setImpOk(null); }} className="block w-full text-sm text-mute file:mr-3 file:min-h-11 file:rounded-lg file:border-0 file:bg-raise file:px-3 file:py-2 file:text-text sm:file:min-h-9" />
          </Field>
          <Check checked={overwrite} onChange={setOverwrite} label="Replace a voice that has the same name" />
          <button type="button" onClick={() => void importProfile()} disabled={!zip || importing} className={btn("accent")}>{importing ? "Importing…" : "Import profile"}</button>
          <ErrorBox message={impErr} />
          {impOk && <p role="status" className="text-sm text-accent">{impOk}</p>}
        </div>
      </Card>
      </div>
    </div>
  );
}
