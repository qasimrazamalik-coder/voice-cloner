# Troubleshooting

Search keywords (Urdu / Roman Urdu): problem, error, masla, kharab, nahi chal raha, مسئلہ, خرابی, کام نہیں کر رہا, slow, crash, out of memory.

## First checks (run the self-test)

1. Open Settings and press Run self-test. It checks the GPU, loads OmniVoice and the two judges, synthesises one Urdu and one English sentence and scores them.
2. Look at the red or orange banner at the top of the page.
3. Look at the API console window for lines starting with a warning sign.

## Connection and access

- "Can't reach the API": start it with `python -m voice_cloner api`, and check that the web app points to http://127.0.0.1:8000 (`web/.env.local`).
- 401 error: the API was started with `VOICE_CLONER_API_KEY`. Enter the same key in Settings, API key, then press Save key.
- 413 upload too large: raise `VOICE_CLONER_MAX_UPLOAD_MB` (default 300).
- 429 too many requests: slow down or raise `VOICE_CLONER_RATE`.
- Browser blocked by CORS: set `VOICE_CLONER_CORS` to your site's address.

## GPU and memory

- No GPU banner: run on a CUDA machine or Google Colab T4.
- Out of memory while rendering: the engine already falls back from a batch to one take at a time; use Draft or Final instead of Max. Close other GPU programs. `POST /api/models/unload` frees memory.
- Out of memory in training: lower the batch tokens in the API; close other programs.

## Voices

- "Reference clip is too short": use at least 3 seconds, ideally 5 to 10.
- Poor clone: check the Clip quality report; re-record in a quiet room, closer to the mic, in the same language as the output.
- Accent is wrong: the reference was in another language.
- Voice not in the list: press Refresh voices and models in the Studio, or save the voice again.

## Generation

- Badge ⚪: judges unavailable. Run the self-test to see which one failed (Whisper or WavLM).
- Many 🔴 parts: record a cleaner reference, add pronunciation rules, shorten very long sentences, use Max quality, keep Auto-fix weak parts on.
- Wrong numbers or dates: write them in words, or check the day-first format (15/03/2026 is the 15th of March).
- A render is slow: first use downloads and loads models; Max quality is 5 takes at 48 steps.
- "Generate something first" on retake: render a script before retaking a part.
- Cancel does not stop instantly: a running render stops between sentences.

## Models

- "No speech model could be loaded": check internet for the first download, disk space and the error list.
- "A trained adapter only works with the base model": choose the base model or no adapter.

## Live

- Microphone unavailable: allow the microphone in the browser; recording needs a secure page (localhost counts).
- "I couldn't hear any speech": speak closer and a bit longer.
- "Speech recognition is unavailable": Whisper failed to load.
- Audio starts late: Live is sentence by sentence, not zero latency; use Fast mode.

## Training

- "Prepare a dataset with this name first": run Cut and transcribe with the same voice name.
- Only a few clips found: add more clean speech (15+ minutes).
- No checkpoints yet: train first, or wait for the first save (every 250 steps by default).
- Adapter is not better than base: run Compare checkpoints, add data, fix transcripts.

## Assistant

- Extractive mode only: no local language model is running. See the assistant and local LLM guide.
- Answers missing: reindex with `POST /api/assistant/reindex` after adding notes.

## Reporting a bug

Open a GitHub issue with what you did (page, settings, a short script), the self-test output and any red message, and where you ran it (Colab T4 or A100, or local GPU and OS). Please do not upload other people's voice recordings to issues.
