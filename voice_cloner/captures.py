"""Captures: recordings, uploads and dictations kept with their transcripts (HOME/captures/{id}.wav + {id}.json).

Any audio a browser can produce (webm/ogg/mp3/m4a/wav) is normalised to mono 24 kHz 16-bit WAV with ffmpeg; plain WAV
files fall back to the stdlib ``wave`` reader when ffmpeg is not installed. Nothing here touches a model."""
import json, os, re, secrets, shutil, subprocess, threading, time, wave
from datetime import datetime, timezone

import numpy as np

from . import engine as E

MAX_SECONDS = 30 * 60
MIN_SECONDS = 0.1
SILENCE_PEAK = 0.002           # int16 peak below this fraction of full scale counts as silence
MAX_LISTED = 500
MAX_TEXT = 200_000
MAX_TITLE = 200
SOURCES = ("upload", "mic", "dictation")
ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
FFMPEG_TIMEOUT = 180
LOCK = threading.RLock()


class CaptureError(ValueError):
    """A problem the user can fix; the message is shown as is."""


class CaptureNotFound(CaptureError):
    pass


# ═════════════ audio normalisation ═════════════
def _ffmpeg():
    return shutil.which("ffmpeg") or ("/usr/local/bin/ffmpeg" if os.path.exists("/usr/local/bin/ffmpeg") else None)


def _decode_ffmpeg(exe, path):
    cmd = [exe, "-nostdin", "-v", "error", "-i", os.path.abspath(path), "-vn", "-ac", "1", "-ar", str(E.SR),
           "-t", str(MAX_SECONDS + 1), "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=FFMPEG_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        raise CaptureError("Reading that audio took too long. Try a shorter or simpler file.") from None
    except OSError as e:
        raise CaptureError(f"Could not run ffmpeg ({e}).") from None
    if r.returncode != 0 or not r.stdout:
        raise CaptureError("Could not read that audio. The file is empty, damaged or not an audio format this app understands.")
    return np.frombuffer(r.stdout[: len(r.stdout) // 2 * 2], dtype="<i2")


def _decode_wave(path):
    try:
        with wave.open(path, "rb") as w:
            ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            if rate <= 0 or ch <= 0: raise CaptureError("That WAV file has an invalid header.")
            if n / rate > MAX_SECONDS + 1: raise CaptureError("That audio is longer than 30 minutes. Trim it and try again.")
            raw = w.readframes(n)
    except (wave.Error, EOFError):
        raise CaptureError("ffmpeg is not installed on this machine, so only plain PCM WAV files can be read. "
                           "Install ffmpeg to upload webm, ogg, mp3 or m4a.") from None
    if width == 1: y = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128
    elif width == 2: y = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(raw[: len(raw) // 3 * 3], dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16); v = np.where(v >= 1 << 23, v - (1 << 24), v)
        y = v.astype(np.float32) / (1 << 23)
    elif width == 4: y = np.frombuffer(raw[: len(raw) // 4 * 4], dtype="<i4").astype(np.float32) / 2**31
    else: raise CaptureError("Unsupported WAV sample size.")
    if ch > 1: y = y[: len(y) // ch * ch].reshape(-1, ch).mean(axis=1)
    if rate != E.SR and len(y):
        m = int(round(len(y) * E.SR / rate)); y = np.interp(np.linspace(0, len(y) - 1, m), np.arange(len(y)), y)
    return (np.clip(y, -1, 1) * 32767).astype("<i2")


def decode_pcm(path):
    """Any audio file → int16 mono 24 kHz samples. Raises CaptureError with a plain message when it cannot be used."""
    exe = _ffmpeg()
    pcm = _decode_ffmpeg(exe, path) if exe else _decode_wave(path)
    seconds = len(pcm) / E.SR
    if seconds > MAX_SECONDS: raise CaptureError("That audio is longer than 30 minutes. Trim it and try again.")
    if seconds < MIN_SECONDS: raise CaptureError("That audio is empty (no sound found in the file).")
    if np.max(np.abs(pcm.astype(np.int32))) < SILENCE_PEAK * 32768:
        raise CaptureError("That audio is silent. Check the microphone or the file and try again.")
    return pcm


def read_wav(path):
    """A normalised WAV as float32 samples (what the engine's ASR expects) → (samples, sample rate)."""
    with wave.open(path, "rb") as w:
        sr, raw = w.getframerate(), w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768, sr


def _write_wav(path, pcm):
    tmp = f"{path}.{secrets.token_hex(3)}.tmp"
    try:
        with wave.open(tmp, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(E.SR); w.writeframes(np.asarray(pcm, dtype="<i2").tobytes())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.remove(tmp)


def normalise(src, dst):
    """Decode ``src`` and write mono 24 kHz 16-bit WAV to ``dst`` → duration in seconds."""
    pcm = decode_pcm(src)
    _write_wav(dst, pcm)
    return round(len(pcm) / E.SR, 2)


# ═════════════ store ═════════════
def root():
    d = os.path.join(E.HOME, "captures"); os.makedirs(d, exist_ok=True); return d


def valid_id(cid):
    return isinstance(cid, str) and bool(ID_RE.match(cid))


def _paths(cid):
    if not valid_id(cid): raise CaptureError("Invalid capture id.")
    d = root()
    return os.path.join(d, cid + ".wav"), os.path.join(d, cid + ".json")


def _write_json(path, data):
    tmp = f"{path}.{secrets.token_hex(3)}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.remove(tmp)


def new_id():
    now = time.time()
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime(now)) + f"{int(now * 1000) % 1000:03d}-{secrets.token_hex(3)}"


def _clean_segments(segments):
    out = []
    for s in segments or []:
        try: out.append({"start": round(float(s["start"]), 2), "end": round(float(s["end"]), 2), "text": str(s["text"])})
        except (KeyError, TypeError, ValueError): continue
    return out


def _check_source(source):
    if source not in SOURCES: raise CaptureError(f"source must be one of {', '.join(SOURCES)}.")
    return source


def public(rec):
    """The list view of a capture (no segments)."""
    return {k: rec.get(k) for k in ("id", "created", "duration", "text", "language", "source", "title", "favorite")}


def create(src_path, source="upload", language=None, text="", segments=None, title=""):
    """Normalise ``src_path`` into the store → the new capture record."""
    _check_source(source)
    with LOCK:
        cid = new_id()
        wav, js = _paths(cid)
        duration = normalise(src_path, wav)
        created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        text = (text or "").strip()[:MAX_TEXT]
        rec = {"id": cid, "created": created, "duration": duration, "text": text, "language": language, "source": source,
               "title": (title or "").strip()[:MAX_TITLE] or text[:48] or f"{source.title()} {created[:16].replace('T', ' ')}",
               "favorite": False, "segments": _clean_segments(segments)}
        try: _write_json(js, rec)
        except Exception:
            if os.path.exists(wav): os.remove(wav)
            raise
    return rec


def get(cid):
    _, js = _paths(cid)
    try:
        with open(js, encoding="utf-8") as fh: return json.load(fh)
    except FileNotFoundError:
        raise CaptureNotFound("No such capture.") from None
    except ValueError:
        raise CaptureError("That capture's data file is damaged.") from None


def list_all():
    """Newest first, at most 500 → list of public records."""
    d = root()
    names = sorted((f[:-5] for f in os.listdir(d) if f.endswith(".json") and valid_id(f[:-5])), reverse=True)[:MAX_LISTED]
    items = []
    for cid in names:
        try: items.append(public(get(cid)))
        except CaptureError: continue
    items.sort(key=lambda r: (r.get("created") or "", r["id"]), reverse=True)
    return items


def update(cid, text=None, title=None, favorite=None):
    with LOCK:
        rec = get(cid)
        if text is not None:
            if not isinstance(text, str): raise CaptureError("text must be a string.")
            rec["text"] = text.strip()[:MAX_TEXT]
        if title is not None:
            if not isinstance(title, str): raise CaptureError("title must be a string.")
            rec["title"] = title.strip()[:MAX_TITLE]
        if favorite is not None:
            if not isinstance(favorite, bool): raise CaptureError("favorite must be true or false.")
            rec["favorite"] = favorite
        _write_json(_paths(cid)[1], rec)
    return rec


def set_transcript(cid, text, segments=None, language=None):
    with LOCK:
        rec = get(cid)
        rec["text"] = (text or "").strip()[:MAX_TEXT]
        rec["segments"] = _clean_segments(segments)
        if language: rec["language"] = language
        _write_json(_paths(cid)[1], rec)
    return rec


def delete(cid):
    wav, js = _paths(cid)
    with LOCK:
        if not os.path.exists(js): raise CaptureNotFound("No such capture.")
        for p in (js, wav):
            try: os.remove(p)
            except FileNotFoundError: pass


def audio_path(cid):
    wav, js = _paths(cid)
    if not os.path.exists(wav) or not os.path.exists(js): raise CaptureNotFound("No such capture.")
    return wav

