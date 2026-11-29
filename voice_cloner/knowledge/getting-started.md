# Getting started with Voice Cloner

Voice Cloner is a free, open-source studio for cloning a voice in Urdu and English. It wraps the OmniVoice speech model. You give it a short recording of a voice, type a script, and it speaks the script in that voice. It also checks its own output with Whisper (were the words right?) and WavLM speaker verification (does it sound like the voice?).

Search keywords (Urdu / Roman Urdu): shuru kaise karein, شروع کیسے کریں, install, setup, pehli dafa.

## What you need

- An NVIDIA GPU with roughly 8 GB of VRAM or more is recommended, plus Python 3.10 or newer. Without a GPU rendering is very slow or fails; the web app shows a warning when no GPU is detected.
- Or use the free Google Colab notebook with a T4 GPU, nothing to install.
- Storage defaults to `~/VoiceCloner`. Change it with `--home DIR` or the `VOICE_CLONER_HOME` environment variable. Voices, adapters, datasets and history live there.

## Option A: Google Colab (free)

1. Open the Colab notebook linked from the README.
2. Choose Runtime, then Change runtime type, then T4 GPU, then Save.
3. Run the three cells and allow Google Drive access so your voices are kept.
4. Open the `gradio.live` link that appears. It also works on a phone.
5. In the app go to Diagnostics and run the self-test, then upload a 5 to 10 second clip and go to the Studio.

## Option B: your own computer, Next.js studio

1. Install the requirements: `pip install -r requirements.txt -r requirements-api.txt` (install the PyTorch build for your CUDA first if needed).
2. Start the API: `python -m voice_cloner api`. It listens on http://127.0.0.1:8000 and serves interactive docs at `/docs`.
3. In a second terminal: `cd web`, copy `.env.example` to `.env.local`, run `npm install`, then `npm run dev`.
4. Open http://localhost:3000.

The older Gradio app still works: `python -m voice_cloner app` opens http://127.0.0.1:7860 (add `--share` for a public link).

## Option C: command line only

`python -m voice_cloner say --voice my_voice --text "Hello" --lang en --quality Draft --out hello.wav`

Other subcommands: `selftest`, `eval` (see the evaluation section of the fine-tuning guide) and, per the build contract for the new features, `mcp` and `agent` (see the MCP guide).

## Your first clone in five steps

1. Open Voices and use the Add a voice card. Give the voice a name, pick the language of the clip, choose a recording.
2. Read the Clip quality report that appears under the file box. Fix problems (too short, noisy, clipped) by re-recording.
3. Optionally type exactly what is said in the clip, then press Save voice.
4. Open Studio. In the shared bar at the top choose your Voice and the Language.
5. Type a script and press Render. Listen, check the colour badges, and press Re-record on any weak part.

## The pages

- Studio: script to mastered audio, batch mode, per-part scores, retake.
- Voices: add voices, hear them, see the clip quality report.
- Live: text to voice streaming, and speak into the mic to hear it in the cloned voice.
- Compare: same text rendered with two model or adapter setups, scores side by side.
- Train: fine-tune a LoRA adapter on 15 to 60 minutes of one speaker.
- History: every finished render with download links.
- Settings: pronunciation rules, self-test, API key, usage summary.
- Assistant (new, per the contract): this chat assistant.

## Troubleshooting first run

- "Can't reach the API": start it with `python -m voice_cloner api`.
- Nothing renders and a red banner says No GPU: use a CUDA machine or Colab.
- 401 error: the API was started with `VOICE_CLONER_API_KEY`; enter the same key in Settings.
- Run Settings, Run self-test to check GPU, models and the accuracy judges in one go.
- No GPU at all but you want to try the interface: `python tests/dev_stub_server.py` runs the real API on silent stand-in models.
