# HTTP API reference

The API is a FastAPI app started with `python -m voice_cloner api` (default http://127.0.0.1:8000). Interactive docs are at `/docs`. It is meant for one person on 127.0.0.1.

Search keywords (Urdu / Roman Urdu): api, endpoint, route, curl, REST, رابطہ, ای پی آئی, programmatic, script se awaz banana.

## Security and limits

- No login by default and CORS only allows `localhost:3000`. Change with `VOICE_CLONER_CORS="https://your.site"`. Do not expose it to the internet without your own authentication.
- Optional API key: set `VOICE_CLONER_API_KEY`; send it as the `X-API-Key` header (or `?key=` for audio and downloads). `/api/health` stays open.
- `VOICE_CLONER_MAX_UPLOAD_MB` (default 300) limits uploads (413 when exceeded). `VOICE_CLONER_RATE` (default 120) limits write requests per minute per client (429 with Retry-After).
- Each browser has its own studio session via the `X-Session` header (or `?session=`).

## Jobs

Slow work (render, retake, batch, live, training, voice saving) runs as a job on one GPU worker. A POST returns `{"job_id": "..."}`.

- `GET /api/jobs/{id}`: final job JSON with `status` (queued, running, done, error, cancelled) and `result` or `message`.
- `GET /api/jobs/{id}/events`: Server-Sent Events with progress, log, audio and train events, ending in done or error.
- `POST /api/jobs/{id}/cancel`: queued jobs never run; a running render stops between sentences; training is stopped.
- `GET /api/jobs`, `GET /api/metrics` for lists and usage.

## Core routes

| Route | Purpose |
|---|---|
| `GET /api/health`, `GET /api/status` | version, GPU, models, adapters, voices, datasets, quality names, styles, train presets |
| `POST /api/selftest` | end-to-end check job |
| `GET /api/voices`, `GET /api/voices/{name}` | list voices; reference text, quality report and audio URL |
| `POST /api/voices` | multipart: name, language, ref_text, denoise, file; saves a voice (job) |
| `POST /api/reference/analyze` | multipart file; returns the clip quality report |
| `POST /api/generate` | JSON render (job) |
| `POST /api/retake` | JSON `{index, text}` redo one part of the current session (job) |
| `GET /api/session`, `GET /api/session/parts/{index}/audio` | parts and part audio of the current session |
| `POST /api/batch` | JSON `{scripts, ...}` with `---` separators (job) |
| `POST /api/live`, `POST /api/live/speak` | streaming text to voice; mic file to voice |
| `GET /api/history`, `GET /api/history/{stamp}/{wav|mp3|srt}` | render history and files |
| `GET /api/pronunciation`, `PUT /api/pronunciation`, `GET /api/pronunciation/preview` | pronunciation rules |
| `GET/POST /api/datasets...`, `POST /api/train`, `POST /api/train/stop`, `POST /api/train/evaluate` | dataset prep, training, checkpoint choice |
| `GET /api/adapters/{name}`, `.../zip`, `DELETE` | adapter info, download, delete |
| `POST /api/eval`, `GET /api/eval`, `POST /api/eval/compare` | fixed-sentence evaluation |
| `POST /api/models/unload` | free memory |
| `GET /api/tools` | function-calling tool manifest for LLMs |

## Generate body

`POST /api/generate` JSON fields: `voice` (required), `text` (required, up to 20000 characters), `language` (Urdu or English, default Urdu), `quality` (Draft, Final or Max; default Final), `speed` 0.5 to 1.5, `pause_scale` 0.2 to 3.0, `adapter`, `model`, `fallback` (default true), `denoise` (default true).

Example:

```
curl -X POST http://127.0.0.1:8000/api/generate -H "Content-Type: application/json" \
  -d '{"voice":"my_voice","language":"English","text":"Hello there.","quality":"Draft"}'
curl http://127.0.0.1:8000/api/jobs/JOB_ID
```

The finished job result holds `stamp`, `parts` (index, text, badge, sim, err, model, heard) and `files` URLs for wav, mp3 and srt.

## New routes (per the build contract)

Assistant: `GET /api/assistant/status`, `GET /api/assistant/search?q=&k=`, `POST /api/assistant/chat` (SSE or JSON), `POST /api/assistant/reindex`.
Export and effects: `GET /api/export/formats`, `GET /api/history/{stamp}/export`, `GET /api/history/{stamp}/bundle`, `POST /api/effects/apply`, `POST /api/effects/presets`, `DELETE /api/effects/presets/{name}`.
Captures and profiles: `POST /api/transcribe`, `/api/captures...`, `GET /api/voices/{name}/export`, `POST /api/voices/import`.
Agent speak: `POST /api/speak` (text, voice, client, language, quality, speed, format), and `GET/PUT/DELETE /api/bindings` mapping a client name to a voice.

## Errors

Errors are HTTP errors with a plain-English `detail`. Typical ones: 400 for a bad voice name or value, 409 for retake before any render, 401 for a wrong API key, 413 too large, 422 for a schema violation, 429 too many requests.

## Troubleshooting

- Browser cannot call the API: CORS; set `VOICE_CLONER_CORS`.
- 401: send `X-API-Key`.
- The job never finishes: only one GPU job runs at a time; check `GET /api/jobs`.
