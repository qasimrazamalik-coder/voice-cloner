"use client";
import Link from "next/link";
import { useApp } from "@/lib/store";
import { Field, Select, Toggle } from "./ui";

/** Voice / language / model / adapter / fallback — shared by Studio, Live and Voices. */
export default function VoiceBar() {
  const { status, s, set } = useApp();
  if (!status) return null;
  const models = status.models.filter(m => m.langs.includes(s.language === "Urdu" ? "ur" : "en") || m.langs.length === 0);
  const pinned = s.model !== status.auto;
  const adapterLocked = pinned && s.model !== status.models[0]?.label;
  return (
    <div className="grid gap-4 rounded-xl border border-line bg-panel p-4 sm:grid-cols-2 lg:grid-cols-[1fr_0.8fr_1.7fr_1fr_auto]">
      <Field label="Voice">
        {status.voices.length ? (
          <Select value={s.voice} onChange={e => set({ voice: e.target.value })}>
            {status.voices.map(v => <option key={v}>{v}</option>)}
          </Select>
        ) : (
          <Link href="/voices" className="block rounded-lg border border-dashed border-line px-3 py-2 text-sm text-accent hover:border-accent">Add your first voice →</Link>
        )}
      </Field>
      <Field label="Language">
        <Select value={s.language} onChange={e => set({ language: e.target.value as "Urdu" | "English" })}>
          {status.languages.map(l => <option key={l}>{l}</option>)}
        </Select>
      </Field>
      <Field label="Speech model" hint={pinned ? "Pinned — only this model is used first" : "Best model first, then fallbacks"}>
        <Select value={s.model} onChange={e => set({ model: e.target.value })}>
          <option value={status.auto}>{status.auto}</option>
          {models.map(m => <option key={m.label} value={m.label}>{m.label}</option>)}
        </Select>
      </Field>
      <Field label="Fine-tuned adapter" hint={adapterLocked ? "Adapters only work with the base model" : undefined}>
        <Select value={s.adapter} onChange={e => set({ adapter: e.target.value })}>
          <option value={status.base_adapter}>{status.base_adapter}</option>
          {status.adapters.map(a => <option key={a}>{a}</option>)}
        </Select>
      </Field>
      <div className="flex items-end pb-2"><Toggle checked={s.fallback} onChange={v => set({ fallback: v })} label="Auto-fix weak parts" /></div>
    </div>
  );
}
