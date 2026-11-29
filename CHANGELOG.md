# Changelog

## Unreleased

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
