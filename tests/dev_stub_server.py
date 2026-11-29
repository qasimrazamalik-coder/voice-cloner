"""Run the real API on top of the CPU test stubs (no GPU, no models) — for trying the web UI and for end-to-end checks.

    python tests/dev_stub_server.py [port]
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: F401 — installs the torch/librosa/omnivoice stand-ins and a temp VOICE_CLONER_HOME
from voice_cloner import engine
engine.configure(os.environ["VOICE_CLONER_HOME"], os.environ["VOICE_CLONER_WORK"])
engine.M["asr_failed"] = engine.M["spk_failed"] = True
# Two ready-made voices, so multi-voice (POST /api/multi, which needs at least 2) can be tried straight away.
# Named to sort after "e2e-voice"; set STUB_NO_SEED=1 to start with an empty voice library.
if not os.environ.get("STUB_NO_SEED"):
    import soundfile
    for _name, _pitch, _text in (("stub-ali", 180, "میرا نام علی ہے۔"), ("stub-sara", 260, "میرا نام سارہ ہے۔")):
        _d = os.path.join(engine.VOICES, _name); os.makedirs(_d, exist_ok=True)
        _t = engine.np.linspace(0, 6, 24000 * 6, dtype=engine.np.float32)
        soundfile.write(os.path.join(_d, "ref.wav"), (engine.np.sin(2 * engine.np.pi * _pitch * _t) * 0.3).astype(engine.np.float32), 24000)
        open(os.path.join(_d, "ref.txt"), "w", encoding="utf-8").write(_text)
if os.environ.get("STUB_JUDGE"):
    # Pretend the judges are running: sentences containing "دوسرا" come out weak, "تیسرا" fair, the rest strong — to see the score colours in the UI.
    def _judge(wav, spoken, lang, ref_emb):
        sim, err = (0.5, 0.4) if "دوسرا" in spoken else (0.75, 0.10) if "تیسرا" in spoken else (0.92, 0.01)
        engine.HEARD[id(wav)] = (wav, spoken.replace("جملہ", "چملہ") if err > 0.3 else spoken)
        return engine.take_score(sim, err), sim, err
    engine.judge = _judge
# Whisper isn't available on the stub: pretend every recording says the same thing, so Captures / dictation can be tried in the UI.
def _transcribe_segments(wav, sr, lang=None, task="transcribe", vad=True):
    dur = max(len(wav) / float(sr), 0.5)
    return [(0.0, dur, "یہ ایک آزمائشی ٹرانسکرپٹ ہے" if lang == "ur" else "This is a stub transcript.", -0.2, 0.01)], lang or "en"
engine.transcribe_segments = _transcribe_segments
import uvicorn
from voice_cloner.api import app
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8000, log_level="warning")
