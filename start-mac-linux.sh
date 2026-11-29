#!/usr/bin/env bash
# Voice Cloner — start the backend on this Mac / Linux computer and open the studio connected to it.
# Usage: ./start-mac-linux.sh            (extra arguments go to `python -m voice_cloner api`, e.g. --new-key)
# Safe by default: listens on 127.0.0.1 only and protects the API with a pairing key. No sudo needed.
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(id -u)" -eq 0 ]; then
  echo "Note: you are running this as root. That is not needed (and not recommended): run it as your normal user."
fi

# 1. Find Python 3.10, 3.11 or 3.12
PY=""
for c in python3.12 python3.11 python3.10 python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,12) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "Python 3.10, 3.11 or 3.12 is needed (newer versions are not supported by the speech model yet)."
  echo "Install it from https://www.python.org/downloads/ (macOS: 'brew install python@3.12'; Ubuntu: 'sudo apt install python3.12-venv'),"
  echo "then run this script again."
  exit 1
fi

# 2. Private virtual environment in .venv (nothing is installed system-wide)
if [ ! -x .venv/bin/python ]; then
  echo "Creating .venv with $("$PY" --version) ..."
  "$PY" -m venv .venv
fi
VPY=.venv/bin/python

# 3. Install the requirements once (again only when requirements*.txt change)
HASH=$("$VPY" -c "import hashlib; print(hashlib.sha256(open('requirements.txt','rb').read() + open('requirements-api.txt','rb').read()).hexdigest())")
if [ "$(cat .venv/.requirements-hash 2>/dev/null || true)" != "$HASH" ]; then
  echo "Installing requirements (the first time takes a while: it downloads the speech model's libraries) ..."
  "$VPY" -m pip install --upgrade pip
  "$VPY" -m pip install -r requirements.txt -r requirements-api.txt
  echo "$HASH" > .venv/.requirements-hash
fi

# 4. GPU check (CPU works, but generating speech is very slow without an NVIDIA GPU)
if ! "$VPY" -c 'import torch, sys; sys.exit(0 if torch.cuda.is_available() else 1)' 2>/dev/null; then
  echo
  echo "WARNING: no CUDA (NVIDIA) GPU found. Voice Cloner will run on the CPU, which is VERY slow."
  echo "         For real use, run it on a PC with an NVIDIA GPU or on Google Colab (see README)."
  echo
fi

# 5. Start the API: prints the connect link (with your private pairing key) and opens it in the browser
exec "$VPY" -m voice_cloner api --open "$@"
