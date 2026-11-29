"use client";
import { useEffect, useRef, useState } from "react";
import { send, upload } from "@/lib/api";
import { PcmPlayer } from "@/lib/pcm";
import { useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import VoiceBar from "@/components/VoiceBar";
import { Button, Card, ErrorBox, Field, Select, Toggle, cx } from "@/components/ui";

export default function Live() {
  const { status, s } = useApp();
  const player = useRef<PcmPlayer>(new PcmPlayer());
  const [text, setText] = useState("");
  const [fast, setFast] = useState(true);
  const [dl, setDl] = useState<string | null>(null);
  const push = (sr: number, pcm: string) => player.current.push(sr, pcm);
  const say = useJob(push);
  const speak = useJob(push);
  const [inLang, setInLang] = useState("Auto");
  const [outMode, setOutMode] = useState("Same language");
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [micErr, setMicErr] = useState<string | null>(null);
  const urdu = s.language === "Urdu";
  const common = { voice: s.voice, adapter: s.adapter || status?.base_adapter, model: s.model || status?.auto, denoise: s.denoise };

  const go = () => {
    player.current.reset(); setDl(null);
    void say.start(() => send("/api/live", { ...common, text, language: s.language, fast }));
  };
  useEffect(() => { if ((say.result || speak.result) && player.current.hasAudio) setDl(player.current.wavUrl()); }, [say.result, speak.result]);

  const startRec = async () => {
    setMicErr(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream); const parts: Blob[] = [];
      mr.ondataavailable = e => parts.push(e.data);
      mr.onstop = () => {
        stream.getTracks().forEach(t => t.stop());
        const form = new FormData();
        form.append("voice", common.voice); form.append("in_lang", inLang); form.append("out_mode", outMode);
        form.append("adapter", String(common.adapter)); form.append("model", String(common.model)); form.append("fast", String(fast));
        form.append("denoise", String(s.denoise)); form.append("file", new Blob(parts, { type: mr.mimeType }), "mic.webm");
        player.current.reset(); setDl(null);
        void speak.start(() => upload("/api/live/speak", form));
      };
      mr.start(); setRec(mr);
    } catch (e) { setMicErr(e instanceof Error ? e.message : "Microphone unavailable"); }
  };
  const stopRec = () => { rec?.stop(); setRec(null); };

  return (
    <>
      <VoiceBar />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Text → voice" hint="Audio starts playing as soon as the first sentence is ready.">
          <textarea value={text} onChange={e => setText(e.target.value)} dir={urdu ? "rtl" : "ltr"} rows={6}
            className={cx("w-full rounded-lg border border-line bg-raise p-3", urdu && "urdu")} placeholder={urdu ? "کچھ لکھیں…" : "Type something to speak…"} />
          <div className="mt-4 flex flex-wrap items-center gap-4">
            <Button onClick={go} disabled={!s.voice || !text.trim() || say.running || speak.running}>{say.running ? "Streaming…" : "Speak"}</Button>
            <Toggle checked={fast} onChange={setFast} label="Fast (one sentence at a time)" />
          </div>
          <div className="mt-3"><ErrorBox message={say.error} /></div>
        </Card>

        <Card title="Your speech → cloned voice" hint="Speak, stop, and hear it back in the selected voice. Pick English output to translate.">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="You speak"><Select value={inLang} onChange={e => setInLang(e.target.value)}><option>Auto</option><option>Urdu</option><option>English</option></Select></Field>
            <Field label="Output"><Select value={outMode} onChange={e => setOutMode(e.target.value)}><option>Same language</option><option>English (translated)</option></Select></Field>
          </div>
          <div className="mt-4">
            {rec ? <Button variant="danger" onClick={stopRec}>■ Stop and convert</Button>
                 : <Button onClick={() => void startRec()} disabled={!s.voice || speak.running || say.running}>{speak.running ? "Converting…" : "● Record"}</Button>}
          </div>
          {speak.heard && <p dir="auto" className="urdu mt-4 rounded-lg border border-line bg-raise p-3 text-sm">{speak.heard}</p>}
          <div className="mt-3 space-y-2"><ErrorBox message={speak.error ?? micErr} /></div>
        </Card>
      </div>
      {dl && <a href={dl} download="live.wav" className="text-sm text-accent underline">Download what you just heard (WAV)</a>}
    </>
  );
}
