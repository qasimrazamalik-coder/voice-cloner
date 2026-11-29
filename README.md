<div align="center">

# 🎙️ Voice Cloner

**Free, open-source voice cloning for Urdu and English.** Clone a voice from a 10-second clip, stream it in real time, or train it on your own recordings.

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/qasimrazamalik-coder/voice-cloner/blob/main/notebooks/Voice_Cloner_Colab.ipynb)
[![tests](https://github.com/qasimrazamalik-coder/voice-cloner/actions/workflows/tests.yml/badge.svg)](https://github.com/qasimrazamalik-coder/voice-cloner/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

</div>

Voice Cloner wraps **[OmniVoice](https://github.com/k2-fsa/OmniVoice)**, an open zero-shot TTS model covering 646 languages (Urdu included, with about 211 hours of Urdu training data), in a complete studio. It writes Urdu in normal Urdu script, checks its own output for accuracy, and runs free on Google Colab.

---

## ✨ Features

| | |
|---|---|
| 🎬 **Studio** | Script → mastered audio. Each part is rendered several times in one GPU batch, and the best take is picked by **Whisper** (were the words right?) and **WavLM speaker verification** (does it sound like the voice?). Every part gets a 🟢🟡🔴 score, and you can edit and retake a single part. Draft / Final / Max quality, style presets, −14 LUFS mastering, **WAV + MP3 + synced SRT subtitles**. |
| 📦 **Batch** | Paste many scripts separated by `---` (or upload a `.txt`) and get one zip with audio and subtitles for each. Built for a week of reels at once. |
| ⚡ **Live** | Streaming: audio starts after the first sentence. **Speak into the mic → hear it in the cloned voice**, optionally translated to English. Spoken Urdu stays in Urdu script (Whisper's habit of writing Urdu as Hindi/Devanagari is corrected). |
| 🧠 **Train** | Fine-tune on **15–60 min** of one speaker: auto-cut and auto-transcribe, **fix transcripts in a table**, LoRA training with a live loss chart, presets plus advanced controls (rank, alpha, dropout, target layers, LR, batch, warm-up, resume). The **best checkpoint is picked automatically** by scoring every checkpoint against the base model. |
| 🔀 **Models + fallback** | Pick the **speech model** in the UI (or `--model` on the command line), or leave it on **Auto**. If a model can't load, the next one is used. A part the judges mark 🔴 is retried with more takes and diffusion steps, then redone on the other registered models, and the best-scoring result is kept (the report shows which model made each part). Add your own with `VOICE_CLONER_EXTRA_MODELS="My model=org/repo"`. Trained adapters stay on the base model they were trained on. |
| 🎯 **Accuracy helpers** | Reference-clip quality meter (length, noise, clipping), automatic pick of the clearest 5–10 s with its exact transcript, Urdu numbers → words (`2026` → دو ہزار چھبیس, `45%` → پینتالیس فیصد, lakh/crore), pronunciation dictionary, Arabic-keyboard letter normalisation. |
| 💬 **Assistant** | A **local, offline-capable chatbot** that answers questions about the app and every step of cloning, from the bundled guides (RAG: heading-aware chunks, BM25 for Urdu script, Roman Urdu and English, optional embeddings). It uses Ollama, LM Studio or llama.cpp when one is running, and falls back to quoting the docs when none is. Answers stream and cite their sources. |
| 🔌 **MCP server** | `python -m voice_cloner mcp` exposes 16 tools (clone a voice, speak, transcribe, effects, export, history, captures, docs search) to any MCP client over stdio or HTTP. See [docs/MCP.md](docs/MCP.md) for copy-paste configs. `python -m voice_cloner agent` drives the same tools from a local Ollama model (source checkout only). |
| 📥 **Export** | WAV, MP3, FLAC, OGG, Opus or M4A at a chosen sample rate, optional loudness normalisation and **effects presets** (Robotic, Radio, Echo Chamber, Deep Voice, Warm Narrator, Podcast Clean, plus your own). A **bundle zip** holds several formats, one file per sentence and SRT. |
| 🎙️ **Captures + dictation** | Record or upload audio, transcribe it with Whisper, keep it in a library, promote a capture to a voice, or send its text to Studio. Voice profiles export and import as a zip. |
| 🧰 **Also** | Voice library, render history, base-vs-trained A/B compare, a one-minute **self-test**, command line, mobile-friendly UI with right-to-left Urdu text boxes. |

---

## 🚀 Quick start — Google Colab (free, nothing to install)

1. Click **[Open in Colab](https://colab.research.google.com/github/qasimrazamalik-coder/voice-cloner/blob/main/notebooks/Voice_Cloner_Colab.ipynb)**.
2. **Runtime → Change runtime type → T4 GPU** → Save.
3. Run the three cells. Allow Google Drive access so your voices are kept.
4. Open the **`https://….gradio.live`** link that appears. It also works on your phone.
5. In the app: **🩺 Diagnostics → Run self-test**, then upload a 5–10 s clip in **🎤 Voice** and go to **🎬 Studio**.

Everything you create is saved to `MyDrive/VoiceCloner/` (voices, adapters, datasets, history).

## 💻 Run on your own computer

Needs an NVIDIA GPU (about 8 GB VRAM or more recommended; the CPU works but is very slow), Python 3.10–3.12 and `ffmpeg` on your PATH (every export format except WAV uses it).

**Easiest: one-click launcher** — connects your PC to the studio at https://voice-cloner-ten.vercel.app.

```bash
git clone https://github.com/qasimrazamalik-coder/voice-cloner
cd voice-cloner
./start-mac-linux.sh          # macOS / Linux
start-windows.bat             # Windows (or double-click it)
```

The launcher checks Python, creates a private `.venv`, installs the requirements the first time (again only when they change), warns if no NVIDIA GPU is found, then starts the backend on `127.0.0.1:8000` and opens the studio already connected to it. It needs no administrator rights. The window shows a **connect link** with a one-time pairing code (it works once, for 10 minutes) and your private pairing key for manual entry: keep the key to yourself (see [SECURITY.md](SECURITY.md)). Next time, run the launcher again; the same key is reused (`./start-mac-linux.sh --new-key` makes a new one).

**By hand / the Gradio app:**

```bash
git clone https://github.com/qasimrazamalik-coder/voice-cloner
cd voice-cloner
pip install -r requirements.txt        # install the PyTorch build for your CUDA first if needed
python -m voice_cloner app             # opens http://127.0.0.1:7860
python -m voice_cloner app --share     # + a public link
```

Command line, no browser:

```bash
python -m voice_cloner say --voice my_voice --file examples/reel_scripts_urdu.txt --out reel.wav
python -m voice_cloner say --ref clip.wav --text "Hello from my cloned voice." --lang en --quality Draft
python -m voice_cloner say --voice my_voice --text "..." --model "Urdu fine-tune"   # pick a model; add --no-fallback to disable retries
python -m voice_cloner selftest
```

Storage defaults to `~/VoiceCloner`. Change it with `--home DIR` or `VOICE_CLONER_HOME`.

---

## ⚛️ Next.js studio + FastAPI backend

Same engine, a faster and cleaner interface (Studio, Voices, Live, Train, History, Settings). The Gradio app keeps working.

```bash
pip install -r requirements.txt -r requirements-api.txt
python -m voice_cloner api            # API on http://127.0.0.1:8000; prints a one-time connect link and your pairing key

cd web && cp .env.example .env.local && npm install
npm run dev                           # studio on http://localhost:3000
```

The voice, language, **speech model**, adapter and **auto-fix/fallback** choice live in one bar shared by every page and are remembered in the browser. Renders, live streaming and training run as jobs on a single GPU worker and report progress over Server-Sent Events. Streamed audio plays as it arrives.

The API is protected by a **pairing key**: created once in `~/VoiceCloner/.api_key`, reused, and printed when the API starts together with a one-click connect link that carries only a single-use pairing code (`--open` opens it, `--new-key` rotates the key). Browsers may call it from `localhost:3000` and the hosted studio at `https://voice-cloner-ten.vercel.app`, and every request must carry the key; audio and downloads use short-lived signed links, never the key. `VOICE_CLONER_UI=https://your-studio.vercel.app` swaps the hosted address; `VOICE_CLONER_CORS="https://a,https://b"` replaces the whole list. `--no-key` runs without a key for local development only (this computer and `localhost:3000`; the hosted studio is refused). Creating a voice requires confirming you own it or have permission, and every file it writes is tagged as AI-generated. Details: [SECURITY.md](SECURITY.md).

**Multi-voice.** `POST /api/multi` renders one text in 2–8 voices side by side (`mode: "simultaneous"`, optional `mix: true` for one track with every voice at once) or a dialogue where each line has its own voice (`mode: "consecutive"`, `lines: [{voice, text}]`, `gap` seconds between lines; WAV/MP3, an SRT with `[Voice]` cues, a transcript and one clip per line). **Advanced controls**: `/api/generate`, `/api/batch` and `/api/multi` take an optional `advanced: {takes, steps, escalate, split_retry}`; `GET /api/status` describes each one (range, preset defaults, help). Field-by-field details are in `docs/CONTRACT.md`.

**Shared or remote use.** `VOICE_CLONER_API_KEY` sets your own key instead of the saved one; also available: `VOICE_CLONER_MAX_UPLOAD_MB` (default 300), `VOICE_CLONER_RATE` (write requests per minute per client, default 120), `VOICE_CLONER_MAX_JOBS_PER_CLIENT` (default 3) and `VOICE_CLONER_BLOCKED_PHRASES`. Ten wrong keys in five minutes lock that address out for five minutes. Each browser keeps its own render session. Anyone with the key has full access, so share it only with people you trust.

**Measure before you tune.** `python -m voice_cloner eval --voice NAME --label baseline` renders a fixed sentence set and records voice match, word error and time; run it again after changing the model, adapter or reference and `python -m voice_cloner eval --compare RUN_A RUN_B` shows which is better. The judges are Whisper and WavLM; if they can't load, the scores are empty and it says so. The Studio's *Compare* page does the same for one text you type.

No GPU? `python tests/dev_stub_server.py` runs the real API on silent stand-in models, to try the interface only.

## ☁️ Hosted studio + your own GPU backend

The studio (`web/`) can live on Vercel, but the backend needs a GPU, so it runs on your machine or a Colab T4 and the hosted page talks to it over a tunnel.

```bash
pip install -r requirements-api.txt        # plus cloudflared on your PATH
python -m voice_cloner up --ui https://your-studio.vercel.app
```

It starts the API, opens a Cloudflare quick tunnel, uses your pairing key (`--new-key` for a fresh one) and prints a link like `https://your-studio.vercel.app/#api=…&pair=…`. Open it once (the code works once, for 10 minutes): the studio exchanges the code for the key, saves the address and key in that browser and removes them from the address bar. You can also enter them by hand in **Settings → Backend address / API key**. In Colab, run the last cell of the notebook instead. Keep the window open; the tunnel address changes each run, and anyone with the key can use your GPU.

## 🎤 Getting the best clone

| Do | Avoid |
|---|---|
| 5–10 s of natural speech, one speaker | music, echo, other voices |
| quiet room, phone or mic 15–20 cm away | shouting or whispering |
| clip in the **same language** you'll generate (Urdu clip → Urdu output) | a reference in another language (the clone inherits its accent) |
| type the exact words of the clip | wrong transcripts |

The **Clip quality** meter under the upload box tells you right away if a clip is too short, noisy or distorted.

## 🧠 Training your own voice

1. **🧠 Train → ① Dataset:** upload 15–60 min of recordings (long files are fine) → **Prepare dataset**. Skim the transcript table, fix wrong words (leave a cell empty to drop that clip), then **Save transcript fixes**.
2. **② Train:** pick a preset (Quick / Standard / Thorough) → **Start training**. Watch the loss go down. On a free T4 expect roughly an hour or more; A100/L4 is much faster. Out of memory? Lower *Batch tokens* in Advanced.
3. **③ Pick best checkpoint:** each checkpoint speaks held-out sentences and is scored against the base model. The winner is saved as your adapter.
4. In the top **🎤 Voice** panel choose your voice **and** your trained adapter.

Training uses OmniVoice's official LoRA recipe (`omnivoice.cli.train`) with single-GPU settings and automatic fp16 on GPUs without bf16 (such as the T4).

---

## 🗂️ Project layout

```
voice_cloner/
  engine.py     models, text normalisation, audio, judging, streaming, training (no UI)
  app.py        Gradio interface — build_app() / launch()
  api.py        FastAPI backend (jobs + SSE) used by the Next.js studio
  __main__.py   command line: app | api | up | say | selftest | mcp
  disclosure.py AI-generated tags for WAV/MP3 files;  guardrails.py  consent + blocked phrases
web/            Next.js (App Router, TypeScript, Tailwind) studio
notebooks/      Voice_Cloner_Colab.ipynb
tests/          CPU test suite (heavy ML libraries are stubbed)
examples/       sample Urdu + English reel scripts
start-windows.bat, start-mac-linux.sh   one-click launchers (venv, install, start the API, open the studio)
```

## 🧪 Tests

```bash
pip install pytest numpy pandas fastapi httpx python-multipart uvicorn
pytest -q
cd web && npm ci && npm run typecheck && npm run build   # frontend
npx playwright install chromium && npm run e2e            # browser tests (real API on stub models + the Next build)
```

The suite runs the whole pipeline (studio, retake, batch, live streaming, voice library, history, dataset tools) on a CPU using stand-ins for the models. It also checks that every button in the app is wired to a handler that accepts its inputs. CI runs it on Python 3.10–3.12.

## ⚠️ Known limitations

- "Real-time" here means **sentence-by-sentence streaming**. The first audio arrives after about the first sentence, so this is not a zero-latency live voice changer.
- Urdu quality depends on OmniVoice's Urdu data. Rare words may need a pronunciation rule.
- Free Colab sessions time out. Your Drive files stay; just run the cells again.
- Full-model fine-tuning isn't exposed (LoRA up to rank 128 is).
- The new Assistant, MCP server, export formats, effects and captures were tested against stand-ins for the models and a stub transcriber, not against real OmniVoice/Whisper, a real Ollama/LM Studio, or a real microphone recording. Treat them as new.
- The MCP client configs in `docs/MCP.md` follow each vendor's published format; Windsurf, Open WebUI, Ollama and Meta are marked unverified there. ChatGPT cannot connect to a static-token server. Only a Python MCP client was run against it.
- Without `VOICE_CLONER_API_KEY` the API refuses requests whose Host is a hostname (other than localhost) and cross-origin writes. Behind a tunnel or reverse proxy, set an API key or list the name in `VOICE_CLONER_ALLOWED_HOSTS`. With a key, it travels in the URL for audio and event streams, so it can appear in access logs.
- MCP `audio_url` downloads from public hosts only, but a prompt-injected model could still use the URL to send data out; set `VOICE_CLONER_MCP_AUDIO_ROOTS` to restrict local files. The `agent` command asks for no confirmation before tool calls.
- `up` was run on the CPU test stand-ins and its auth/CORS were probed locally; the Cloudflare tunnel, Colab cell and a Vercel-hosted page talking to a live backend were not run. Quick-tunnel addresses are temporary, and browsers may ask permission before an https page talks to `http://127.0.0.1`.
- Not borrowed from Voicebox: multiple TTS engines, a multi-track stories editor, personalities, global-hotkey dictation, and the desktop app.

## 🛡️ Responsible use

Clone **only your own voice or voices you have clear permission to use.** Don't use this to impersonate people, deceive, or bypass voice-based security. Many countries regulate synthetic media; label AI-generated audio where appropriate. The author is not responsible for misuse.

## 🙏 Credits

- [OmniVoice](https://github.com/k2-fsa/OmniVoice) by k2-fsa (Apache-2.0): the speech model and LoRA training recipe
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper): transcription and accuracy checking
- [WavLM speaker verification](https://huggingface.co/microsoft/wavlm-base-plus-sv) by Microsoft: voice-similarity scoring
- [Gradio](https://gradio.app): the web interface

## 📄 License

[MIT](LICENSE) © 2026 Qasim Raza Malik. Model weights keep their own licenses (OmniVoice: Apache-2.0).

**Contact:** iamqasimrazamalik@gmail.com · Issues and pull requests are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md).
