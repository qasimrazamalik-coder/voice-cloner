"""Run the real API on top of the CPU test stubs (no GPU, no models) — for trying the web UI and for end-to-end checks.

    python tests/dev_stub_server.py [port]
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: F401 — installs the torch/librosa/omnivoice stand-ins and a temp VOICE_CLONER_HOME
from voice_cloner import engine
engine.configure(os.environ["VOICE_CLONER_HOME"], os.environ["VOICE_CLONER_WORK"])
engine.M["asr_failed"] = engine.M["spk_failed"] = True
import uvicorn
from voice_cloner.api import app
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8000, log_level="warning")
