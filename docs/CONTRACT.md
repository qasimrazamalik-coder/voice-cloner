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
- Browser origins: `http://localhost:3000`, `http://127.0.0.1:3000` and the hosted studio `https://voice-cloner-ten.vercel.app` are allowed by CORS **when the backend runs with a key** (the default). `VOICE_CLONER_UI` replaces the hosted address (empty = none); `VOICE_CLONER_CORS`, when set, is the whole list. Preflights from an allowed origin that carry `Access-Control-Request-Private-Network: true` get `Access-Control-Allow-Private-Network: true`. Key-less mode: see "Security contract" below.

## Security contract (pairing key, signed links, consent)
**Pairing key.** `python -m voice_cloner api` / `up` always run with a key: `VOICE_CLONER_API_KEY` if set, else `<home>/.api_key` (created once with `secrets.token_urlsafe(32)`, mode 0600, reused; `--new-key` rotates it). On start `api` prints:
```
  Local address : http://127.0.0.1:8000
  Connect link  : https://voice-cloner-ten.vercel.app/#api=http%3A%2F%2F127.0.0.1%3A8000&key=<key>
  API key       : <key>
```
Since the audit the link carries a **one-time pairing code** instead of the key: `…/#api=http%3A%2F%2F127.0.0.1%3A8000&pair=<code>` (the studio origin follows `VOICE_CLONER_UI`, the port follows `--port`; `up` uses its tunnel address; `--open` opens the link). The raw key is still printed (`API key :`) for manual entry. The studio must keep accepting `#…&key=` from older backends. `--no-key` (loopback `--host` only; refused otherwise) and the CPU test stub run **key-less**.
- **Pairing** — `POST /api/pair` body `{"code": "<code>"}` (open: no key needed; CORS allowed for the allowed origins) → `200 {"key": "<api key>"}` once. Same code again → **410** "already used"; unknown or expired code → **401**; key-less backend → **409**; missing `code` → 422. Codes are `secrets.token_urlsafe(16)`, single-use, valid 10 min, kept in memory (a restart forgets them). Limits: 10 attempts / minute / IP → 429; every 401/410 counts towards the lockout; a valid code works even during a lockout.
  `POST /api/pair/new` (needs the key) → `{"code": "<code>", "expires_in": 600, "link"?: "<studio>/#api=<this backend's address as the request saw it>&pair=<code>"}` — for Settings → "pair another device". `link` is omitted when `VOICE_CLONER_UI` is empty.
- `GET /api/health` is always open → exactly `{"ok": true, "auth_required": bool, "version": str}`. `auth_required: false` = key-less backend.
- Every other `/api/*` request (except `POST /api/pair`) needs one of: header `X-API-Key: <key>` (preferred, all methods); for **GET/HEAD only** a valid signed URL (`?sig=…&exp=…`, see below); or the deprecated `?key=<key>` query (still accepted for one release, logs a warning once — do not use it in new code). Missing → 401; wrong → 401 and counts towards lockout.
- **Host check** (DNS rebinding) applies with and without a key: the `Host` must be `localhost`, `*.localhost`, an IP literal, or listed in `VOICE_CLONER_ALLOWED_HOSTS` (`up` adds its tunnel hostname automatically) → else 403.
- **Lockout:** 10 wrong keys / invalid signatures / bad pairing codes from one client IP within 5 min → for 5 min, further *wrong* credentials from that IP get **429** with `Retry-After`. **Valid credentials (header key, valid signed URL, `?key=`, valid pairing code) always pass**, even while locked. Correct keys, missing keys, *expired* links and failures from no-cors cross-site loads (`Sec-Fetch-Site: cross-site` with no `Origin`, e.g. `<img src=…?key=wrong>`) never count. `/api/health` stays open.
- **Model / adapter allow-list:** `model` must be `"Auto — best model, with fallbacks"`, a label from `GET /api/status` → `models[].label` (or that model's `id`); `adapter` must be `"None (base model)"` or a name from `status.adapters`. Applies to generate, batch, multi, live, `/api/live/speak` (form fields), eval → otherwise **400** "Unknown model…" / "Unknown adapter…".
- `/docs`, `/redoc` and `/openapi.json` are turned off.
- **Key-less mode** (`auth_required: false`): only loopback clients are answered (others 403); a request with an `Origin` header must be a local origin (`localhost`, `127.0.0.1`, `[::1]`, `*.localhost`, any port) for **every** method, else 403; requests without `Origin` pass unless they carry `Sec-Fetch-Site: cross-site` (a no-cors load from another site) → 403. The hosted studio therefore cannot use a key-less backend: show "start the backend normally and use its connect link".
- **Signed links** — `POST /api/sign` (needs the key) body `{"paths": ["/api/…", …]}` (1–200) or `{"path": "/api/…"}`, optional `"expires_in": 60–86400` seconds (default 3600) → `{"urls": {"<path as given>": "<path>?<its query>&sig=<token>&exp=<unix>"}, "exp": <unix>}` plus `"url"` when a single `path` was sent. Each path must start with `/api/`, be ≤ 2048 chars, and match a GET endpoint (else 400; `/api/sign` and `/api/pair*` are not signable). Existing query parameters are kept (`sig`/`exp`/`key` are dropped). `token = base64url_nopad(HMAC-SHA256(key, "GET|<decoded path>|<canonical query>|<exp>"))` where canonical query = all parameters except `sig`, `exp` and `after`, sorted by (name, value), `application/x-www-form-urlencoded`. The signature binds method + path + query + expiry: **sign the full path including `session=` and any other parameter**; the only parameter you may add or change afterwards is `after` (EventSource reconnects with `after=N`). Parameter order does not matter. `exp` must be 1–12 ASCII digits (else 401). A signed URL is valid until `exp` for that exact path only, and is accepted for GET and HEAD. Expired → 401 `"This link has expired…"` (re-sign); tampered / other path → 401. Rotating the key invalidates all links. In key-less mode `/api/sign` returns the paths unchanged and `"exp": null`.
  Use signed URLs for everything the browser loads by itself: `<audio src>`, `EventSource` on `/api/jobs/{id}/events`, download links (history wav/mp3/srt, export, bundle, multi files, batch zips, adapter zips, voice audio, part audio). Never put the key in a URL.
- **Job cap:** at most `VOICE_CLONER_MAX_JOBS_PER_CLIENT` (default 3) queued + running jobs per client IP; one more → **429** `"You already have N job(s) waiting or running (limit 3 per client)…"` with `Retry-After: 10`. The per-minute write rate limit (`VOICE_CLONER_RATE`, 429) is unchanged.
- **Response headers** on every response: `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`; `/api/*` JSON and SSE add `Cache-Control: no-store`; zip / srt / txt downloads always carry `Content-Disposition: attachment` (audio stays inline).
- **Consent:** every route that creates a voice requires `consent: true` = "I own this voice or have the speaker's permission to clone it", else **400** with that explanation:
  `POST /api/voices` (multipart field `consent=true`), `POST /api/voices/import` (multipart `consent=true`), `POST /api/captures/{cid}/promote` (JSON `"consent": true`), `POST /api/datasets/prepare` (multipart `consent=true`; it also saves a voice reference), `POST /api/voices/{name}/candidates` (multipart `consent=true`; a candidate can become the voice's reference). `POST /api/voices/{name}/candidates/{cid}/apply` re-records the consent time. The voice's `meta.json` stores `{"consent": true, "consent_at": "<ISO-8601 UTC>"}`.
  `GET /api/voices` → `{"voices": [names], "consent": {name: bool}}` (`false` for voices made before this release — they keep working; show a "no consent recorded" badge). `GET /api/voices/{name}` adds `"consent": bool, "consent_at": str|null`.
- **AI disclosure:** every WAV the backend writes (renders, history, multi takes/mix/dialogue/line clips, effects versions, exports, bundle stems, `/api/session/parts/{i}/audio`) has a RIFF LIST/INFO chunk `ICMT="AI-generated with Voice Cloner (voice: <name>)"`, `ISFT="Voice Cloner <version>"`; every MP3 an ID3v2 `COMM` + `TSSE` with the same text. Audio samples are unchanged. History meta has `"ai_generated": true`.
- **Blocked phrases:** if `VOICE_CLONER_BLOCKED_PHRASES` names a file (one phrase per line, `#` comments), `POST /api/generate`, `/api/batch`, `/api/multi`, `/api/live`, `/api/retake`, `/api/speak` with a text containing a listed phrase → **400** ("…blocked on this backend…"); an unreadable list → 503. Matching is on a normalised form of both sides (NFKC, case-folded, invisible format characters removed, Arabic letters folded to Urdu, harakat stripped, punctuation → space, spaces collapsed), on the raw text and on the text after pronunciation rules/number expansion. `/api/live/speak` checks the transcribed text before synthesising (the job ends with an `error` event). Off by default.

## Existing routes you may call (already built)
`GET /api/status`, `GET /api/voices`, `GET /api/voices/{name}`, `POST /api/voices` (multipart: name, language, ref_text, denoise, file → job), `POST /api/reference/analyze`, `POST /api/generate` (JSON: voice, language, text, quality, speed, pause_scale, adapter, model, fallback, denoise → job), `POST /api/retake`, `GET /api/session`, `GET /api/jobs/{id}` (final job JSON incl. `status`, `result`, `message`), `GET /api/jobs/{id}/events` (SSE), `POST /api/jobs/{id}/cancel`, `GET /api/history`, `GET /api/history/{stamp}/{wav|mp3|srt}`, `POST /api/batch`, `POST /api/train`, `GET /api/eval`, `POST /api/eval`.
Auth: header `X-API-Key` (or a signed URL for GET/HEAD — see "Security contract"); browser session header `X-Session`.
