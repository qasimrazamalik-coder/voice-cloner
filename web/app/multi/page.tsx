"use client";
import Link from "next/link";
import { KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { MULTI_LIMITS, MultiLimits, MultiLine, MultiSeqResult, MultiSimResult, send } from "@/lib/api";
import { advancedBody, renderBody, useApp } from "@/lib/store";
import { useJob } from "@/lib/useJob";
import { parseScript, ParseFail, ParseResult } from "@/lib/script";
import { Dict, show, useT } from "@/lib/i18n";
import AdvancedPanel from "@/components/AdvancedPanel";
import { AiNotice, AssetAudio, AssetLink } from "@/components/Asset";
import { Check, Notice, SmallButton, btn, tall } from "@/components/controls";
import { Button, Card, ErrorBox, Field, Progress, Select, Slider, Toggle, cx } from "@/components/ui";

const MIN_VOICES = 2;
const pct = (x: number | null | undefined) => (x == null ? "—" : `${(x * 100).toFixed(0)}%`);
const clock = (sec: number) => { const m = Math.floor(sec / 60), s = sec - m * 60; return `${m}:${s.toFixed(1).padStart(4, "0")}`; };

/** "1,234 / 5,000 characters", red when over. */
function Counter({ n, max, label, id }: { n: number; max: number; label: string; id?: string }) {
  return <span id={id} aria-live="polite" className={cx("text-xs", n > max ? "font-medium text-bad" : n > max * 0.9 ? "text-warn" : "text-mute")}>{label}: {n.toLocaleString()} / {max.toLocaleString()}</span>;
}

function Scores({ sim, err, badge }: { sim: number | null; err: number | null; badge: string }) {
  const { t } = useT();
  return (
    <span className="text-[11px] text-mute">
      <span title={t.badge[badge]} aria-label={t.badge[badge] ?? t.badge["⚪"]} className="me-1 text-sm">{badge}</span>
      {t.multi.scores(pct(sim), pct(err))}
    </span>
  );
}

function Downloads({ files, zip }: { files: Record<string, string | undefined>; zip: string }) {
  const { t } = useT();
  return (
    <div className="flex flex-wrap gap-2">
      {Object.entries(files).filter((e): e is [string, string] => !!e[1]).map(([k, u]) => <AssetLink key={k} path={u} download className={btn("ghost")}>{k.toUpperCase()}</AssetLink>)}
      <AssetLink path={zip} download className={btn("accent")}>{t.multi.zip}</AssetLink>
      <AiNotice className="basis-full" />
    </div>
  );
}

/** Shared request body: the Studio's render settings without the single voice, plus any changed advanced values. */
function useBase() {
  const { status, s } = useApp();
  return () => {
    const { voice: _voice, ...rest } = renderBody(s, status);
    const advanced = advancedBody(s, status);
    return { ...rest, ...(advanced && { advanced }) };
  };
}

function Simultaneous({ voices, urdu, lim }: { voices: string[]; urdu: boolean; lim: MultiLimits }) {
  const MAX_VOICES = lim.max_voices;
  const { t } = useT(); const x = t.multi; const n = (v: number) => v.toLocaleString();
  const [picked, setPicked] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [mix, setMix] = useState(false);
  const [tried, setTried] = useState(false);
  const job = useJob<MultiSimResult>();
  const base = useBase();
  useEffect(() => setPicked(p => p.filter(v => voices.includes(v))), [voices]);
  const toggle = (v: string) => setPicked(p => (p.includes(v) ? p.filter(x => x !== v) : p.length >= MAX_VOICES ? p : [...p, v]));
  const problems = [
    picked.length < MIN_VOICES && x.pickMin(MIN_VOICES, picked.length),
    picked.length > MAX_VOICES && x.pickMax(MAX_VOICES),
    !text.trim() && x.needText,
  ].filter(Boolean) as string[];
  const chars = text.length, total = chars * Math.max(picked.length, 1);
  const over = [
    chars > lim.sim_text_chars && x.textOver(n(chars), n(lim.sim_text_chars)),
    total > lim.sim_total_chars && x.totalOver(picked.length, n(chars), n(total), n(lim.sim_total_chars)),
  ].filter(Boolean) as string[];
  const go = () => {
    setTried(true);
    if (problems.length || over.length) return;
    void job.start(() => send("/api/multi", { ...base(), mode: "simultaneous", voices: picked, text, mix }));
  };
  const r = job.result;

  if (voices.length < MIN_VOICES) return <NeedVoices have={voices.length} />;
  return (
    <div className="space-y-6">
      <Card title={x.voicesTitle} hint={x.voicesHint(MIN_VOICES, MAX_VOICES)}>
        <fieldset>
          <legend className="sr-only">{x.voicesLegend}</legend>
          <div className="grid gap-x-4 sm:grid-cols-2 lg:grid-cols-4">
            {voices.map(v => (
              <Check key={v} checked={picked.includes(v)} onChange={() => toggle(v)} label={v}
                className={cx(!picked.includes(v) && picked.length >= MAX_VOICES && "opacity-50")} />
            ))}
          </div>
        </fieldset>
        <p className="mt-2 text-xs text-mute" aria-live="polite">{x.picked(picked.length, MAX_VOICES)}{picked.length >= MAX_VOICES && x.mostAtOnce}</p>
      </Card>
      <Card title={x.text}>
        <textarea value={text} onChange={e => setText(e.target.value)} dir={urdu ? "rtl" : "ltr"} rows={5} aria-label={x.textAria} maxLength={lim.sim_text_chars} aria-describedby="sim-count"
          placeholder={urdu ? x.simPhUr : x.simPhEn}
          className={cx("w-full resize-y rounded-lg border border-line bg-raise p-3 text-text placeholder:text-mute/60", urdu && "urdu")} />
        <div className="mt-1 flex flex-wrap gap-x-4">
          <Counter id="sim-count" n={chars} max={lim.sim_text_chars} label={x.characters} />
          {picked.length > 1 && <Counter n={total} max={lim.sim_total_chars} label={x.allVoices(picked.length)} />}
        </div>
        <div className="mt-3"><Check checked={mix} onChange={setMix} label={x.mix} /></div>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <Button onClick={go} disabled={job.running || over.length > 0}>{job.running ? x.generating : picked.length >= MIN_VOICES ? x.generateN(picked.length) : x.generate}</Button>
          <span className="text-xs text-mute">{x.oneByOne}</span>
        </div>
        <div className="mt-4 space-y-3">
          {over.length > 0 && <div role="alert" data-testid="multi-limits" className="rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad"><ul className="list-inside list-disc">{over.map(p => <li key={p}>{p}</li>)}</ul></div>}
          {tried && problems.length > 0 && <div role="alert" data-testid="multi-problems" className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn"><ul className="list-inside list-disc">{problems.map(p => <li key={p}>{p}</li>)}</ul></div>}
          <Progress frac={job.frac} desc={job.desc} running={job.running} onCancel={job.cancel} cancelling={job.cancelling} />
          <ErrorBox message={job.error} />
        </div>
      </Card>
      {r && (
        <Card title={x.results} hint={x.resultsHint}>
          {r.mix && (
            <div className="mb-5 rounded-lg border border-accent/40 bg-accent-dim/20 p-3" data-testid="mix">
              <p className="text-sm font-medium">{x.together}</p>
              <AssetAudio controls className="mt-2 w-full" path={r.mix.wav} aria-label={x.together} />
              <div className="mt-2 flex flex-wrap gap-2">
                <AssetLink path={r.mix.wav} download className={btn("ghost")}>WAV</AssetLink>
                {r.mix.mp3 && <AssetLink path={r.mix.mp3} download className={btn("ghost")}>MP3</AssetLink>}
              </div>
            </div>
          )}
          <ul className="grid gap-4 md:grid-cols-2">
            {r.takes.map(tk => (
              <li key={tk.voice} className="min-w-0 rounded-lg border border-line p-3" data-testid="take">
                <div className="flex items-baseline justify-between gap-2">
                  <p className="truncate text-sm font-medium" dir="auto">{tk.voice}</p>
                  {tk.duration != null && <span dir="ltr" className="shrink-0 text-xs text-mute">{tk.duration.toFixed(1)} s</span>}
                </div>
                <AssetAudio controls className="mt-2 w-full" path={tk.files.wav} aria-label={x.audio(tk.voice)} />
                <div className="mt-1"><Scores sim={tk.sim} err={tk.err} badge={tk.badge} /></div>
                <div className="mt-2 flex flex-wrap gap-2">
                  <AssetLink path={tk.files.wav} download className={btn("ghost")} aria-label={x.dl(tk.voice, "WAV")}>WAV</AssetLink>
                  {tk.files.mp3 && <AssetLink path={tk.files.mp3} download className={btn("ghost")} aria-label={x.dl(tk.voice, "MP3")}>MP3</AssetLink>}
                </div>
              </li>
            ))}
          </ul>
          <div className="mt-5"><AssetLink path={r.zip} download className={btn("accent")}>{x.zip}</AssetLink><AiNotice className="mt-2" /></div>
        </Card>
      )}
    </div>
  );
}

function Consecutive({ voices, urdu, lim }: { voices: string[]; urdu: boolean; lim: MultiLimits }) {
  const MAX_LINES = lim.max_lines;
  const { t } = useT(); const x = t.multi; const n = (v: number) => v.toLocaleString();
  const nextId = useRef(3);
  type Row = { id: number; voice: string; text: string };
  const [rows, setRows] = useState<Row[]>(() => [{ id: 1, voice: voices[0] ?? "", text: "" }, { id: 2, voice: voices[1] ?? voices[0] ?? "", text: "" }]);
  const [paste, setPaste] = useState("");
  const [parsed, setParsed] = useState<ParseResult | null>(null);
  const [gap, setGap] = useState(0.4);
  const [tried, setTried] = useState(false);
  const [playing, setPlaying] = useState<MultiLine | null>(null);
  const job = useJob<MultiSeqResult>();
  const base = useBase();
  const known = useMemo(() => new Set(voices), [voices]);
  // Fill empty speaker slots once voices arrive (the page can load before the backend answers).
  useEffect(() => { if (voices.length) setRows(rs => rs.map((r, i) => (r.voice ? r : { ...r, voice: voices[i % voices.length] }))); }, [voices]);

  const update = (id: number, p: Partial<Row>) => setRows(rs => rs.map(r => (r.id === id ? { ...r, ...p } : r)));
  const add = () => setRows(rs => (rs.length >= MAX_LINES ? rs : [...rs, { id: nextId.current++, voice: rs.length ? voices[(voices.indexOf(rs[rs.length - 1].voice) + 1) % voices.length] ?? voices[0] : voices[0] ?? "", text: "" }]));
  const remove = (id: number) => setRows(rs => rs.filter(r => r.id !== id));
  const move = (i: number, d: -1 | 1) => setRows(rs => { const j = i + d; if (j < 0 || j >= rs.length) return rs; const n = [...rs]; [n[i], n[j]] = [n[j], n[i]]; return n; });
  const importScript = () => {
    const p = parseScript(paste, voices);
    setParsed(p);
    if (p.rows.length) setRows(p.rows.slice(0, MAX_LINES).map(r => ({ ...r, id: nextId.current++ })));
  };

  const problems: string[] = [];
  if (!rows.length) problems.push(x.addLine1);
  if (rows.length > MAX_LINES) problems.push(x.atMostLines(MAX_LINES));
  rows.forEach((r, i) => {
    if (!known.has(r.voice)) problems.push(x.unknownVoice(i + 1, r.voice));
    if (!r.text.trim()) problems.push(x.lineEmpty(i + 1));
  });
  const total = rows.reduce((a, r) => a + r.text.length, 0);
  const over: string[] = [];
  rows.forEach((r, i) => { if (r.text.length > lim.line_chars) over.push(x.lineOver(i + 1, n(r.text.length), n(lim.line_chars))); });
  if (total > lim.dialogue_total_chars) over.push(x.dialogueOver(n(total), n(lim.dialogue_total_chars)));
  if (rows.length > MAX_LINES) over.push(x.linesOver(rows.length, MAX_LINES));
  const go = () => {
    setTried(true); setPlaying(null);
    if (problems.length || over.length) return;
    void job.start(() => send("/api/multi", { ...base(), mode: "consecutive", lines: rows.map(r => ({ voice: r.voice, text: r.text.trim() })), gap }));
  };
  const r = job.result;

  if (!voices.length) return <NeedVoices have={0} />;
  return (
    <div className="space-y-6">
      <Card title={x.scriptTitle} hint={x.scriptHint}>
        <ol className="space-y-3">
          {rows.map((row, i) => (
            <li key={row.id} className="rounded-lg border border-line p-3" data-testid="script-row">
              <div className="flex flex-wrap items-end gap-2">
                <span className="w-7 shrink-0 pb-3 text-xs text-mute">#{i + 1}</span>
                <div className="min-w-36 flex-1">
                  <Field label={x.speaker}>
                    <Select className={tall} value={known.has(row.voice) ? row.voice : ""} onChange={e => update(row.id, { voice: e.target.value })} aria-label={x.speakerFor(i + 1)}>
                      {!known.has(row.voice) && <option value="">{x.chooseVoice}</option>}
                      {voices.map(v => <option key={v}>{v}</option>)}
                    </Select>
                  </Field>
                </div>
                <div className="flex gap-1">
                  <SmallButton onClick={() => move(i, -1)} disabled={i === 0} aria-label={x.moveUp(i + 1)}>↑</SmallButton>
                  <SmallButton onClick={() => move(i, 1)} disabled={i === rows.length - 1} aria-label={x.moveDown(i + 1)}>↓</SmallButton>
                  <SmallButton tone="quiet" onClick={() => remove(row.id)} aria-label={x.removeLine(i + 1)}>{x.remove}</SmallButton>
                </div>
              </div>
              <textarea value={row.text} onChange={e => update(row.id, { text: e.target.value })} dir={urdu ? "rtl" : "ltr"} rows={2} aria-label={x.lineText(i + 1)}
                placeholder={urdu ? x.linePhUr : x.linePhEn}
                maxLength={lim.line_chars} aria-describedby={`line-count-${row.id}`}
                className={cx("mt-2 w-full resize-y rounded-lg border border-line bg-raise p-2.5 text-text placeholder:text-mute/60", urdu && "urdu")} />
              {row.text.length > lim.line_chars * 0.8 ? <Counter id={`line-count-${row.id}`} n={row.text.length} max={lim.line_chars} label={x.characters} /> : <span id={`line-count-${row.id}`} className="sr-only">{x.charsOf(row.text.length, lim.line_chars)}</span>}
            </li>
          ))}
        </ol>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <SmallButton onClick={add} disabled={rows.length >= MAX_LINES}>{x.addLine}</SmallButton>
          <span className="text-xs text-mute">{x.lines(rows.length, MAX_LINES)}</span>
          <Counter n={total} max={lim.dialogue_total_chars} label={x.dialogueChars} />
        </div>

        <details className="mt-5 rounded-lg border border-line">
          <summary className="flex min-h-11 cursor-pointer items-center px-3 text-sm font-medium sm:min-h-10">{x.paste}</summary>
          <div className="space-y-3 border-t border-line p-3">
            <p className="text-xs text-mute">{x.pasteHint}</p>
            <pre dir="ltr" className="overflow-x-auto rounded-lg bg-raise p-2 text-xs text-mute">{`${voices[0]}: Assalam o alaikum\n${voices[1] ?? voices[0]}: Hello, kaise hain?`}</pre>
            <textarea value={paste} onChange={e => setPaste(e.target.value)} dir="auto" rows={6} aria-label={x.pasteAria}
              className="urdu w-full resize-y rounded-lg border border-line bg-raise p-2.5 text-sm" />
            <SmallButton onClick={importScript} disabled={!paste.trim()}>{x.useScript}</SmallButton>
            {parsed && (
              <div className="space-y-2" aria-live="polite">
                {parsed.rows.length > 0 && <Notice tone="ok">{x.imported(parsed.rows.length)}</Notice>}
                {parsed.failed.length > 0 && (
                  <div role="alert" data-testid="parse-failed" className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">
                    <p>{x.failed(parsed.failed.length, parsed.rows.length > 0)}</p>
                    <ul className="mt-1 list-inside list-disc text-xs">
                      {parsed.failed.map(f => <li key={f.line}>{x.failedLine(f.line, reasonText(x, f.reason))}</li>)}
                    </ul>
                    <p className="mt-1 text-xs">{x.yourVoices(voices.join(", "))}</p>
                  </div>
                )}
              </div>
            )}
          </div>
        </details>

        <div className="mt-5 max-w-sm">
          <Slider label={x.gap} value={gap} min={0} max={3} step={0.1} onChange={setGap} />
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <Button onClick={go} disabled={job.running || over.length > 0}>{job.running ? x.generating : x.generateDialogue}</Button>
        </div>
        <div className="mt-4 space-y-3">
          {over.length > 0 && <div role="alert" data-testid="multi-limits" className="rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad"><ul className="list-inside list-disc">{over.slice(0, 8).map(p => <li key={p}>{p}</li>)}</ul></div>}
          {tried && problems.length > 0 && <div role="alert" data-testid="multi-problems" className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn"><ul className="list-inside list-disc">{problems.slice(0, 8).map(p => <li key={p}>{p}</li>)}</ul>{problems.length > 8 && <p className="text-xs">{x.more(problems.length - 8)}</p>}</div>}
          <Progress frac={job.frac} desc={job.desc} running={job.running} onCancel={job.cancel} cancelling={job.cancelling} />
          <ErrorBox message={job.error} />
        </div>
      </Card>

      {r && (
        <Card title={x.dialogue} hint={x.dialogueHint}>
          <AssetAudio controls className="w-full" path={r.files.wav} aria-label={x.whole} />
          <div className="mt-3"><Downloads files={r.files} zip={r.zip} /></div>
          <ul className="mt-5 divide-y divide-line rounded-lg border border-line">
            {r.lines.map(l => (
              <li key={l.index} className="flex flex-wrap items-start gap-3 px-3 py-2.5" data-testid="dialogue-line">
                <div className="min-w-0 flex-1 basis-56">
                  <p className="text-xs text-mute"><bdi className="font-medium text-text">{l.voice}</bdi> · <span dir="ltr">{clock(l.start)}–{clock(l.end)}</span></p>
                  <p dir={urdu ? "rtl" : "ltr"} className={cx("mt-0.5", urdu && "urdu text-base")}>{l.text}</p>
                  <Scores sim={l.sim} err={l.err} badge={l.badge} />
                </div>
                <SmallButton onClick={() => setPlaying(l)} aria-pressed={playing?.index === l.index} aria-label={x.playLineN(l.index)}>{x.playLine}</SmallButton>
              </li>
            ))}
          </ul>
          {playing && <AssetAudio key={playing.index} controls autoPlay className="mt-3 w-full" path={playing.file} aria-label={x.lineAudio(playing.index)} />}
        </Card>
      )}
    </div>
  );
}

function NeedVoices({ have }: { have: number }) {
  const { t } = useT(); const x = t.multi;
  return (
    <Card title={have ? x.needOne : x.needFirst}>
      <p className="text-sm text-mute">
        {have ? x.haveOne(have, MIN_VOICES) : x.needSaved}
        {x.eachVoice}
      </p>
      <Link href="/voices" className={btn("accent", "mt-4")}>{x.goVoices}</Link>
    </Card>
  );
}

const TABS = [{ id: "sim" }, { id: "seq" }] as const;
const reasonText = (x: Dict["multi"], r: ParseFail) => (r.kind === "noSpeaker" ? x.noSpeaker : r.kind === "notVoice" ? x.notVoice(r.name) : x.nothingAfter);

export default function Multi() {
  const { status, s, set, conn } = useApp();
  const { t, lang } = useT(); const x = t.multi;
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("sim");
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const urdu = s.language === "Urdu";
  const voices = useMemo(() => status?.voices ?? [], [status]);
  const lim: MultiLimits = { ...MULTI_LIMITS, ...(status?.multi_limits ?? {}) };
  const onKey = (e: KeyboardEvent, i: number) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const next = (e.key === "ArrowRight") !== (lang === "ur");          // in right-to-left, the right arrow goes back
    const j = (i + (next ? 1 : TABS.length - 1)) % TABS.length;
    setTab(TABS[j].id); refs.current[j]?.focus();
  };

  return (
    <>
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{x.title}</h1>
        <p className="mt-1 text-sm text-mute">{x.intro}</p>
      </div>

      {!status ? (
        <Notice tone="warn">
          {conn === "checking" ? x.connecting : <>{x.needBackend}<Link href="/guide#start" className="underline">{x.startIt}</Link>{x.thenBack}</>}
        </Notice>
      ) : (
        <>
          <div className="grid gap-4 rounded-xl border border-line bg-panel p-4 sm:grid-cols-3">
            <Field label={t.voiceBar.language}>
              <Select className={tall} value={s.language} onChange={e => set({ language: e.target.value as "Urdu" | "English" })}>
                {status.languages.map(l => <option key={l} value={l}>{show(t.lang, l)}</option>)}
              </Select>
            </Field>
            <Field label={t.studio.quality}>
              <Select className={tall} value={s.quality} onChange={e => set({ quality: e.target.value })}>
                {status.quality.map(q => <option key={q} value={q.split(" ")[0]}>{show(t.quality, q)}</option>)}
              </Select>
            </Field>
            <div className="flex items-end pb-2"><Toggle checked={s.fallback} onChange={v => set({ fallback: v })} label={t.voiceBar.autofix} /></div>
            <p className="text-[11px] text-mute sm:col-span-3">{x.follows}<Link href="/" className="underline">{t.nav.studio}</Link>{x.followsTail}</p>
          </div>
          <AdvancedPanel />

          <div role="tablist" aria-label={x.tablist} className="grid grid-cols-2 gap-1 rounded-xl border border-line bg-panel p-1">
            {TABS.map((tb, i) => (
              <button key={tb.id} ref={el => { refs.current[i] = el; }} type="button" role="tab" id={`tab-${tb.id}`} aria-selected={tab === tb.id} aria-controls={`panel-${tb.id}`}
                tabIndex={tab === tb.id ? 0 : -1} onClick={() => setTab(tb.id)} onKeyDown={e => onKey(e, i)}
                className={cx("min-h-11 rounded-lg px-3 py-2 text-start text-sm transition", tab === tb.id ? "bg-raise text-text" : "text-mute hover:text-text")}>
                <span className="block font-medium">{tb.id === "sim" ? x.simLabel : x.seqLabel}</span>
                <span className="block text-xs text-mute">{tb.id === "sim" ? x.simSub : x.seqSub}</span>
              </button>
            ))}
          </div>
          {/* Both panels stay mounted so a running job keeps streaming (and unsaved rows survive) while the other tab is open. */}
          <div role="tabpanel" id="panel-sim" aria-labelledby="tab-sim" hidden={tab !== "sim"}><Simultaneous voices={voices} urdu={urdu} lim={lim} /></div>
          <div role="tabpanel" id="panel-seq" aria-labelledby="tab-seq" hidden={tab !== "seq"}><Consecutive voices={voices} urdu={urdu} lim={lim} /></div>
        </>
      )}
    </>
  );
}
