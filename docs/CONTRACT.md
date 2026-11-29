# Voice Cloner v2 — build contract (assistant, MCP, export, effects, captures)

This file is the single agreed interface between the modules being built in parallel.
`voice_cloner/api.py` is owned by the integrator and is the only file that wires modules in.

## File ownership (never edit a file you do not own)

| Owner | Files |
|---|---|
| **A — assistant** | `voice_cloner/rag.py`, `voice_cloner/knowledge/*.md`, `tests/test_rag.py` |
| **B1 — audio tools** | `voice_cloner/audiotools.py`, `voice_cloner/routes_audio.py`, `tests/test_audiotools.py` |
| **B2 — captures/profiles/speak** | `voice_cloner/captures.py`, `voice_cloner/profiles.py`, `voice_cloner/routes_captures.py`, `tests/test_captures.py` |
| **C — MCP** | `voice_cloner/toolspec.py`, `voice_cloner/mcp_server.py`, `voice_cloner/__main__.py` (add `mcp` and `agent` subcommands only), `scripts/ollama_agent.py`, `docs/MCP.md`, `tests/test_mcp.py` |
| **D — frontend** | everything under `web/` except `web/e2e/` and `web/playwright.config.ts` |
| Integrator | `voice_cloner/api.py`, `voice_cloner/engine.py`, `tests/conftest.py`, `tests/dev_stub_server.py`, `tests/test_api.py`, README, CHANGELOG, `requirements*.txt`, `pyproject.toml`, `.github/` |

Need a change in an integrator file (new dependency, an engine helper)? Do not edit it — say exactly what you need in your final report.
Do not run `git commit`, `git push`, `git add` or `git checkout`. Do not touch `.gitignore`.

## How a route module plugs in

Each route module exposes `register(app, ctx)`; the integrator calls it inside `create_app()`.
`ctx` is a `types.SimpleNamespace` with:

- `ctx.E` — the engine module (`voice_cloner.engine`). Paths: `E.HOME`, `E.VOICES`, `E.HISTORY`, `E.ADAPTERS`; `E.SR` (24000); `E.list_voices()`, `E.save_voice(name, audio_path, ref_text, language, denoise)`, `E.transcribe_segments(wav_np, sr, lang)` → `([(start, end, text, avg_logprob, no_speech_prob)], lang)`, `E.new_stamp()`, `E.make_srt(texts, spans)`, `E.safe_name(s)`, `E.peak_norm`, `E.master(audio, sr, target_lufs)`.
- `ctx.submit(kind, fn)` → `Job` (`.id`); `fn(job)` runs on the single GPU worker and its return value becomes the job result. Route returns `{"job_id": job.id}`.
- `ctx.progress_cb(job)` → `cb(frac, desc)`.
- `ctx.tmp_folder()` → new temp dir (caller must `shutil.rmtree` it). `ctx.save_upload(upload, folder)` → saved path.
- `ctx.safe_id(value, what="name")` → value or raises HTTP 400. Always run user-supplied ids/names through it before building a path.
- `ctx.sessions()` → dict of per-browser studio state (`{"chunks": [...], "spans": [...], "stamp": ...}`), `ctx.current_sid()` → current session id.
- `ctx.history_path(stamp, ext)` → `f"{E.HISTORY}/{stamp}.{ext}"`.
- `ctx.JobCancelled` — exception class.

History entry on disk: `HISTORY/{stamp}.wav` (24 kHz mono mix), optional `.mp3` / `.srt`, and `{stamp}.json` with `title, language, duration, voice, adapter, models, sentences[...]` (read the engine `render()` to see exactly what is stored, including any spans).

Write requests are guarded by the app's API-key + rate limit middleware already; do not re-implement it. Errors are `HTTPException` with a plain-English `detail`.

## HTTP routes

### A — assistant (`rag.register`)
- `GET  /api/assistant/status` → `{backend: "ollama"|"openai"|"extractive", model, url, reachable, docs, chunks, embeddings: bool, hint}`
- `GET  /api/assistant/search?q=&k=5` → `{results: [{id, title, source, heading, text, score}]}`
- `POST /api/assistant/chat` body `{messages: [{role: "user"|"assistant", content}], k?: 5, stream?: true}`
  - `stream=true` → `text/event-stream`, each line `data: {json}`: `{"type":"sources","sources":[...]}` first, then `{"type":"token","text":"…"}` repeated, then `{"type":"done","mode":"llm"|"extractive","model":…}`; failure → `{"type":"error","message":…}`.
  - `stream=false` → `{answer, sources, mode, model}`.
- `POST /api/assistant/reindex` → `{docs, chunks}`

### B1 — export + effects (`routes_audio.register`)
- `GET  /api/export/formats` → `{formats: [{id,label,ext,mime,lossy}], sample_rates: [...], presets: [{name, builtin, chain}], effects: {type: {param: {min,max,default,label}}}}`
- `GET  /api/history/{stamp}/export?format=wav|mp3|flac|ogg|opus|m4a&sample_rate=&normalize=true|false&preset=&effects=<url-encoded JSON chain>&preview=true|false` → the audio file as an attachment (`preview=true` → first 8 s inline, no attachment header).
- `GET  /api/history/{stamp}/bundle?formats=wav,mp3&stems=true&srt=true` → zip (mix in each format, `.srt`, per-sentence stems sliced by the stored spans when present, `info.json`).
- `POST /api/effects/apply` body `{stamp, preset?: str, chain?: [{type, params}], label?: str}` → creates a **new** history entry (original untouched; meta gets `parent` and `effects`) → `{stamp, files: {wav, mp3?, srt?}}`.
- `POST /api/effects/presets` body `{name, chain}` / `DELETE /api/effects/presets/{name}` → custom presets in `HOME/effects_presets.json`. Built-ins: Robotic, Radio, Echo Chamber, Deep Voice, Warm Narrator, Podcast Clean.

### B2 — captures, transcription, voice bundles, agent speak (`routes_captures.register`)
- `POST /api/transcribe` multipart `file`, `language=Auto|Urdu|English`, `save=true` → job; result `{id?, text, segments: [{start,end,text}], language, duration}`.
- `GET  /api/captures` → `{items: [{id, created, duration, text, language, source: "upload"|"mic"|"dictation", title, favorite}]}`
- `GET/PUT/DELETE /api/captures/{id}` (PUT body `{text?, title?, favorite?}`); `GET /api/captures/{id}/audio`
- `POST /api/captures/{id}/retranscribe` body `{language}` → job
- `POST /api/captures/{id}/promote` body `{name, language, denoise}` → job; creates a voice from the capture audio + its transcript.
- `GET  /api/voices/{name}/export` → zip (`ref.wav`, `ref.txt`, `voice.json`, candidate references if any)
- `POST /api/voices/import` multipart `file` (zip), `overwrite=false` → `{name, voices}` (reject zip-slip, absurd sizes, missing ref.wav)
- `POST /api/speak` body `{text, voice?, client?, language?, quality?, speed?, format?}` → job (agent voice output; when `voice` is empty it uses the binding for `client`, then the first voice). Result is the usual render payload plus `{"bound_voice": name}`.
- `GET /api/bindings` → `{bindings: {client: voice}}`; `PUT /api/bindings` body `{client, voice}`; `DELETE /api/bindings/{client}`; stored in `HOME/bindings.json`.
- Storage: `HOME/captures/{id}.wav` + `{id}.json`.

### C — tool spec for LLMs (`toolspec`, served by the integrator at `GET /api/tools`)
- `toolspec.TOOLS` — list of `{name, description, parameters (JSON schema)}` in OpenAI function-calling shape, single source of truth for the MCP server, the Ollama agent and `GET /api/tools`.
- `toolspec.call_tool(name, args, client)` → dict; `client` is a small HTTP client for this REST API (`base_url`, optional API key, session id). It must wait for jobs by polling `GET /api/jobs/{id}` (final record has `status` and `result`) with a timeout, and save generated audio to a local folder (default `~/VoiceCloner/mcp-out`), returning the file path.

### Integrator — multi-voice, advanced controls, hosted-studio access
- Shared render settings (`POST /api/generate`, `/api/batch`, `/api/multi`) accept an optional `advanced` object; every key is optional and an absent key / `null` means "as today":
  `{"takes": 1–5, "steps": 8–64, "escalate": bool, "split_retry": bool}` (unknown keys → 422). `takes` = takes per sentence (one GPU batch, best kept), `steps` = OmniVoice `num_step`, `escalate` = retry 🔴 sentences with 5 takes / +16 steps (default: on when `fallback` is on and takes > 1), `split_retry` = the last retry stage, sentence split in two (default true).
  `GET /api/status` → `"advanced": {key: {type: "int"|"bool", min?, max?, step?, default, by_quality?, label, help}}`; `default: null` = follow the quality preset (`by_quality` gives the preset value) or, for `escalate`, the fallback switch.
- `POST /api/multi` → `{job_id}` (progress over the usual SSE). Body = shared settings (no `voice`) plus:
  - `mode: "simultaneous"`, `voices: [2–8 unique saved voices]`, `text: 1–5000 chars`, `mix: false` — the same text in every voice. Result:
    `{"mode":"simultaneous","stamp","takes":[{"voice","files":{"wav","mp3"?},"sim","err","badge","duration"}],"mix":{"wav","mp3"?}|null,"zip"}`. `mix=true` adds one track with all voices speaking at once (padded to the longest take, summed, mastered, peak ≤ 0.98) and adds that track to history.
  - `mode: "consecutive"`, `lines: [{voice, text: 1–2000 chars}]` (1–200), `gap: 0.4` (0–3 s) — a dialogue. Result:
    `{"mode":"consecutive","stamp","lines":[{"index","voice","text","sim","err","badge","start","end","file"}],"files":{"wav","mp3"?,"srt","txt"},"zip"}`. SRT cues start with `[Voice] `, txt has `Voice: text` per line, `file` is that line cut from the mastered dialogue. The dialogue is added to history (meta also has `mode` and `speakers`).
  - `sim`/`err`/`badge` of a take or line = worst part (lowest voice match, highest word error). `mp3` is present only when the soundfile build can write MP3.
  - Work caps: simultaneous `len(voices) × len(text)` ≤ 40000, consecutive total line characters ≤ 20000 (422 naming the limit and the current total). `GET /api/status` → `"multi_limits": {"max_voices":8,"sim_text_chars":5000,"sim_total_chars":40000,"max_lines":200,"line_chars":2000,"dialogue_total_chars":20000}`.
  - `advanced` values are strictly typed: `"3"`, `2.0`, `"yes"`, `1` for a bool → 422.
  - Only the newest 50 `HOME/multi/<stamp>` folders are kept; older ones are deleted after a render unless `HISTORY/<stamp>.json` still exists. History sorts `multi-<stamp>` entries by their timestamp.
  - Errors: wrong/missing mode fields, voice count, line count, lengths, `gap`, `advanced` → 422; invalid or unknown voice name, bad quality → 400.
- `GET /api/multi/{stamp}/{file}` serves those files (`stamp` = `multi-…`, file names `[\w-]+.(wav|mp3|srt|txt|zip)`, stored in `HOME/multi/{stamp}/`). Every URL in a multi result is this path; fetch it through the studio's `asset()` like history files.
- No-key mode allows the browser origins `http://localhost:3000`, `http://127.0.0.1:3000` and the hosted studio `https://voice-cloner-ten.vercel.app` (CORS and the Origin guard). `VOICE_CLONER_UI` replaces the hosted address (empty = none); `VOICE_CLONER_CORS`, when set, is the whole list. Preflights from an allowed origin that carry `Access-Control-Request-Private-Network: true` get `Access-Control-Allow-Private-Network: true`.

## Existing routes you may call (already built)
`GET /api/status`, `GET /api/voices`, `GET /api/voices/{name}`, `POST /api/voices` (multipart: name, language, ref_text, denoise, file → job), `POST /api/reference/analyze`, `POST /api/generate` (JSON: voice, language, text, quality, speed, pause_scale, adapter, model, fallback, denoise → job), `POST /api/retake`, `GET /api/session`, `GET /api/jobs/{id}` (final job JSON incl. `status`, `result`, `message`), `GET /api/jobs/{id}/events` (SSE), `POST /api/jobs/{id}/cancel`, `GET /api/history`, `GET /api/history/{stamp}/{wav|mp3|srt}`, `POST /api/batch`, `POST /api/train`, `GET /api/eval`, `POST /api/eval`.
Auth: optional header `X-API-Key`; browser session header `X-Session`.
