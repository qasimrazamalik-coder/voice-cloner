# Changelog

## Unreleased

- **Assistant (local RAG chatbot)** — `/assistant` page and `/api/assistant/*`: 15 bundled guides on every page and step, hybrid retrieval, streaming cited answers, auto-detected Ollama / LM Studio / llama.cpp, extractive fallback with no model.
- **MCP server** — `python -m voice_cloner mcp` (stdio or streamable HTTP, bearer token off loopback), 16 tools, docs as resources, 3 prompts; `GET /api/tools`; `python -m voice_cloner agent` for a local Ollama model; client setup in `docs/MCP.md` and Settings.
- **Downloads and effects** — export as WAV/MP3/FLAC/OGG/Opus/M4A with sample rate and loudness options, effects presets and custom presets, bundle zip with stems and SRT, history export routes. Requires `ffmpeg` for non-WAV formats.
- **From Voicebox** — captures library and dictation (Whisper), voice profile export/import, agent voice bindings and `/api/speak`, model unload.
- **Hosted studio** — `python -m voice_cloner up --ui URL` runs the API behind a Cloudflare quick tunnel with a generated API key and prints a connect link; the studio's backend address is configurable at runtime (Settings or a `#api=…&key=…` link) so one Vercel build works with any backend; Colab notebook cell 4.
- **Security** — Host and Origin checks when no API key is set (DNS rebinding, cross-site form posts), streaming upload cap, CGNAT and UNC paths blocked for MCP, optional `VOICE_CLONER_MCP_AUDIO_ROOTS`, whole-id matching, LLM key sent only to an explicitly configured URL.

- **Hardening (API)** — per-browser studio sessions (`X-Session`), optional API key (`VOICE_CLONER_API_KEY`, header or `?key=`), upload size limit (`VOICE_CLONER_MAX_UPLOAD_MB`) and per-client rate limit (`VOICE_CLONER_RATE`), finished jobs persisted to disk so a restart doesn't lose them, `POST /api/jobs/{id}/cancel` (queued jobs never run; a running render stops between sentences; training is stopped), queue position, `GET /api/metrics`.
- **Cloning quality** — Urdu/English text prep now reads dates (day first), clock times, `Rs.`/`$` amounts and titles (`Dr.`, `Mr.`); weak sentences that survive the extra-takes retry are split at a comma (or the middle) and re-rendered as two halves, kept only if they score better; the judge's transcript ("heard") is stored per part and shown for non-green parts; `python -m voice_cloner eval` renders a fixed 12-sentence set per language and saves voice match, word error and time per run (`--compare A B` to compare runs; also `/api/eval`); several candidate reference clips per voice can be scored against each other and the winner applied (the old reference is kept).
- **Fine-tuning** — dataset clips are flagged (unsure transcript, too short/long, clipping, mostly silence, text/length mismatch); the held-out test split now holds out whole source recordings when there are three or more; optional early stop after N test-loss checks without improvement; adapters record their base model and training run, can be downloaded as a zip and deleted; a training estimate that warns under ~10 min of speech and gives a time only from speed measured on this machine.
- **Studio UI** — waveform with a coloured band per sentence (click to jump), script autosave with a restore button, Compare page (same text, two model/adapter setups, scores side by side), cancel button and queue position on every job, API-key field and usage summary in Settings, skip link, labelled script box, touch-sized controls and a scrollable nav at 375 px, reduced-motion support. Browser tests under `web/e2e` (Playwright) run in CI.

- **Next.js studio + FastAPI backend** — `python -m voice_cloner api` serves the engine over HTTP (jobs on one GPU worker, progress/log/audio/training events over SSE, validated file serving, CORS limited to localhost:3000); `web/` is a Next.js 15 / React 19 / Tailwind 4 interface with Studio (batch, per-part scores, retake), Voices, Live (streamed playback, mic → cloned voice), Train (dataset prep, transcript editing, loss chart, checkpoint comparison), History and Settings (pronunciation rules, self-test). Shared voice / model / adapter / fallback bar. Optional `api` extra and `requirements-api.txt`; the Gradio app is unchanged.

- **Selectable speech models + fallback chain** — model dropdown (Auto / OmniVoice base / community Urdu fine-tune / any Hugging Face id) in every tab, `--model` and `--no-fallback` on the CLI, `VOICE_CLONER_EXTRA_MODELS` to register more. A model that fails to load is skipped; parts still 🔴 after a retry with more takes (5) and steps (+16) are redone on the other models, keeping the best-scoring result. The report and history record the model used per part.
- A saved voice's cached prompt is reused only on the base model; other models rebuild it from the clip.

## 1.0.0 — 2026-10-13

First public release.

- **Studio** — script → mastered audio; best-of-N takes rendered in one GPU batch and judged by Whisper (words) + WavLM speaker verification (voice); 🟢🟡🔴 score per part; edit-and-retake one part; Draft / Final / Max quality; style presets; −14 LUFS mastering; WAV + MP3 + synced SRT.
- **Batch** — many scripts (separated by `---`) → one zip.
- **Live** — sentence-by-sentence streaming; speak into the mic and hear it back in the cloned voice, optionally translated to English. Urdu speech always stays in Urdu script (Whisper's Hindi/Devanagari mislabel is corrected).
- **Train** — dataset prep (auto-cut, auto-transcribe, editable transcripts), LoRA fine-tuning with live loss chart, presets + advanced controls, resume, automatic best-checkpoint selection against the base model.
- **Accuracy helpers** — reference-clip quality meter, clearest 5–10 s auto-picked with its transcript, Urdu numbers → words, pronunciation dictionary, Arabic-keyboard letter normalisation.
- Voice library, history, A/B compare, one-minute self-test, CLI (`voice-cloner app | say | selftest`), Colab notebook, CPU test suite + CI.
