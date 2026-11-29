"use client";
import { useEffect, useState } from "react";
import { get, HistoryItem } from "@/lib/api";
import { AiNotice, AssetAudio, AssetLink } from "@/components/Asset";
import EffectsPanel from "@/components/EffectsPanel";
import ExportMenu from "@/components/ExportMenu";
import { Card, ErrorBox } from "@/components/ui";
import { useT } from "@/lib/i18n";

function Entry({ h }: { h: HistoryItem }) {
  const [fx, setFx] = useState(false);
  const { t } = useT();
  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 dir="auto" className="urdu text-base">{h.title || h.stamp}</h3>
        <span dir="auto" className="text-xs text-mute">{h.stamp} · {h.language} · {h.duration ? `${h.duration.toFixed(1)}s` : ""} · {h.voice}{h.adapter && !h.adapter.startsWith("(") ? ` · ${h.adapter}` : ""}</span>
      </div>
      {h.files.wav && <AssetAudio controls preload="none" className="mt-3 w-full" path={h.files.wav} />}
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        {Object.entries(h.files).map(([k, u]) => <AssetLink key={k} path={u} download className="text-accent underline">{k.toUpperCase()}</AssetLink>)}
        <ExportMenu stamp={h.stamp} hasSrt={!!h.files.srt} />
      </div>
      <AiNotice className="mt-2" />
      <details onToggle={e => setFx(e.currentTarget.open)} className="mt-3 rounded-lg border border-line">
        <summary className="flex min-h-11 cursor-pointer items-center px-3 text-sm font-medium sm:min-h-10">{t.history.effects}</summary>
        <div className="border-t border-line p-3 sm:p-4">{fx && <EffectsPanel stamp={h.stamp} />}</div>
      </details>
    </Card>
  );
}

export default function History() {
  const [items, setItems] = useState<HistoryItem[] | null>(null);
  const { t } = useT();
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { get<{ items: HistoryItem[] }>("/api/history").then(r => setItems(r.items)).catch(e => setErr(e instanceof Error ? e.message : String(e))); }, []);
  return (
    <>
      <ErrorBox message={err} />
      {!items && !err && <p role="status" className="text-sm text-mute">{t.history.loading}</p>}
      {items?.length === 0 && <Card><p className="text-sm text-mute">{t.history.empty}</p></Card>}
      {items?.map(h => <Entry key={h.stamp} h={h} />)}
    </>
  );
}
