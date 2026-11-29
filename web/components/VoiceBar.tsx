"use client";
import Link from "next/link";
import { show, useT } from "@/lib/i18n";
import { useApp } from "@/lib/store";
import { Field, Select, Toggle } from "./ui";

/** Voice / language / model / adapter / fallback — shared by Studio, Live and Voices. */
export default function VoiceBar() {
  const { status, s, set } = useApp();
  const { t } = useT(); const v = t.voiceBar;
  if (!status) return null;
  const models = status.models.filter(m => m.langs.includes(s.language === "Urdu" ? "ur" : "en") || m.langs.length === 0);
  const pinned = s.model !== status.auto;
  const adapterLocked = pinned && s.model !== status.models[0]?.label;
  return (
    <div className="grid gap-4 rounded-xl border border-line bg-panel p-4 sm:grid-cols-2 lg:grid-cols-[1fr_0.8fr_1.7fr_1fr_auto]">
      <Field label={v.voice}>
        {status.voices.length ? (
          <Select value={s.voice} onChange={e => set({ voice: e.target.value })}>
            {status.voices.map(x => <option key={x}>{x}</option>)}
          </Select>
        ) : (
          <Link href="/voices" className="block rounded-lg border border-dashed border-line px-3 py-2 text-sm text-accent hover:border-accent">{v.addFirst}</Link>
        )}
      </Field>
      <Field label={v.language}>
        <Select value={s.language} onChange={e => set({ language: e.target.value as "Urdu" | "English" })}>
          {status.languages.map(l => <option key={l} value={l}>{show(t.lang, l)}</option>)}
        </Select>
      </Field>
      <Field label={v.model} hint={pinned ? v.pinned : v.bestFirst}>
        <Select value={s.model} onChange={e => set({ model: e.target.value })}>
          <option value={status.auto}>{status.auto}</option>
          {models.map(m => <option key={m.label} value={m.label}>{m.label}</option>)}
        </Select>
      </Field>
      <Field label={v.adapter} hint={adapterLocked ? v.adapterLocked : undefined}>
        <Select value={s.adapter} onChange={e => set({ adapter: e.target.value })}>
          <option value={status.base_adapter}>{status.base_adapter}</option>
          {status.adapters.map(a => <option key={a}>{a}</option>)}
        </Select>
      </Field>
      <div className="flex items-end pb-2"><Toggle checked={s.fallback} onChange={x => set({ fallback: x })} label={v.autofix} /></div>
    </div>
  );
}
