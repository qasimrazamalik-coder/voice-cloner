"use client";
import { useEffect, useState } from "react";
import { asset, get, HistoryItem } from "@/lib/api";
import { Card, ErrorBox } from "@/components/ui";

export default function History() {
  const [items, setItems] = useState<HistoryItem[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { get<{ items: HistoryItem[] }>("/api/history").then(r => setItems(r.items)).catch(e => setErr(e instanceof Error ? e.message : String(e))); }, []);
  return (
    <>
      <ErrorBox message={err} />
      {items?.length === 0 && <Card><p className="text-sm text-mute">Nothing rendered yet. Your finished audio will appear here.</p></Card>}
      {items?.map(h => (
        <Card key={h.stamp}>
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 dir="auto" className="urdu text-base">{h.title || h.stamp}</h3>
            <span className="text-xs text-mute">{h.stamp} · {h.language} · {h.duration ? `${h.duration.toFixed(1)}s` : ""} · {h.voice}{h.adapter && !h.adapter.startsWith("(") ? ` · ${h.adapter}` : ""}</span>
          </div>
          {h.files.wav && <audio controls preload="none" className="mt-3 w-full" src={asset(h.files.wav)} />}
          <div className="mt-2 flex gap-4 text-sm">{Object.entries(h.files).map(([k, u]) => <a key={k} href={asset(u)} download className="text-accent underline">{k.toUpperCase()}</a>)}</div>
        </Card>
      ))}
    </>
  );
}
