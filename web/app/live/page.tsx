"use client";
import { useEffect, useRef, useState } from "react";
import { send, upload } from "@/lib/api";
import { PcmPlayer } from "@/lib/pcm";
import { useApp } from "@/lib/store";
import { show, useT } from "@/lib/i18n";
import { useJob } from "@/lib/useJob";
import VoiceBar from "@/components/VoiceBar";
import { AiNotice } from "@/components/Asset";
import { Button, Card, ErrorBox, Field, Select, Toggle, cx } from "@/components/ui";

export default function Live() {
  const { status, s } = useApp();
  const { t } = useT(); const x = t.live;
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
    } catch (e) { setMicErr(e instanceof Error ? e.message : x.micUnavailable); }
  };
  const stopRec = () => { rec?.stop(); setRec(null); };

  return (
    <>
      <VoiceBar />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title={x.textTitle} hint={x.textHint}>
          <textarea value={text} onChange={e => setText(e.target.value)} dir={urdu ? "rtl" : "ltr"} rows={6}
            className={cx("w-full rounded-lg border border-line bg-raise p-3", urdu && "urdu")} placeholder={urdu ? x.phUr : x.phEn} />
          <div className="mt-4 flex flex-wrap items-center gap-4">
            <Button onClick={go} disabled={!s.voice || !text.trim() || say.running || speak.running}>{say.running ? x.streaming : x.speak}</Button>
            <Toggle checked={fast} onChange={setFast} label={x.fast} />
          </div>
          <div className="mt-3"><ErrorBox message={say.error} /></div>
        </Card>

        <Card title={x.speechTitle} hint={x.speechHint}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={x.youSpeak}><Select value={inLang} onChange={e => setInLang(e.target.value)}>{["Auto", "Urdu", "English"].map(l => <option key={l} value={l}>{show(t.lang, l)}</option>)}</Select></Field>
            <Field label={x.output}><Select value={outMode} onChange={e => setOutMode(e.target.value)}><option value="Same language">{x.same}</option><option value="English (translated)">{x.translated}</option></Select></Field>
          </div>
          <div className="mt-4">
            {rec ? <Button variant="danger" onClick={stopRec}>{x.stop}</Button>
                 : <Button onClick={() => void startRec()} disabled={!s.voice || speak.running || say.running}>{speak.running ? x.converting : x.record}</Button>}
          </div>
          {speak.heard && <p dir="auto" className="urdu mt-4 rounded-lg border border-line bg-raise p-3 text-sm">{speak.heard}</p>}
          <div className="mt-3 space-y-2"><ErrorBox message={speak.error ?? micErr} /></div>
        </Card>
      </div>
      {dl && <div><a href={dl} download="live.wav" className="text-sm text-accent underline">{x.download}</a><AiNotice className="mt-1" /></div>}
    </>
  );
}
