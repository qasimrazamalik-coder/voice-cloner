"""Audio export + effects: WAV I/O, resampling, loudness, ffmpeg encoding, an effects chain, presets and zip bundles.

Self-contained on purpose: only numpy + scipy + the ``ffmpeg`` binary (found on PATH, optional for WAV).
Nothing here imports torch / engine, so it is cheap to import and easy to test.
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import zipfile
from fractions import Fraction

import numpy as np
from scipy import signal
from . import disclosure

# ═════════════════════════ errors ═════════════════════════


class FFmpegMissing(RuntimeError):
    """ffmpeg is not installed (or not on PATH) but a lossy format was requested."""


class EncodeError(RuntimeError):
    """ffmpeg ran but failed (or timed out)."""


# ═════════════════════════ formats ═════════════════════════

FORMATS = [
    {"id": "wav", "label": "WAV (lossless)", "ext": "wav", "mime": "audio/wav", "lossy": False},
    {"id": "flac", "label": "FLAC (lossless, smaller)", "ext": "flac", "mime": "audio/flac", "lossy": False},
    {"id": "mp3", "label": "MP3", "ext": "mp3", "mime": "audio/mpeg", "lossy": True},
    {"id": "ogg", "label": "OGG Vorbis", "ext": "ogg", "mime": "audio/ogg", "lossy": True},
    {"id": "opus", "label": "Opus", "ext": "opus", "mime": "audio/ogg", "lossy": True},
    {"id": "m4a", "label": "M4A (AAC)", "ext": "m4a", "mime": "audio/mp4", "lossy": True},
]
_FORMAT_BY_ID = {f["id"]: f for f in FORMATS}
SAMPLE_RATES = [16000, 22050, 24000, 44100, 48000]
BIT_DEPTHS = {16: "PCM_16", 24: "PCM_24", 32: "FLOAT"}
OPUS_RATES = (16000, 24000, 48000)          # libopus cannot take 22.05 / 44.1 kHz directly
PREVIEW_SECONDS = 8.0
MAX_CHAIN_LEN = 16

# per-format ffmpeg arguments: (muxer, codec args)
_FFMPEG_ARGS = {
    "mp3": ("mp3", ["-c:a", "libmp3lame", "-b:a", "192k", "-id3v2_version", "3"]),
    "flac": ("flac", ["-c:a", "flac", "-compression_level", "5"]),
    "ogg": ("ogg", ["-c:a", "libvorbis", "-q:a", "5"]),
    "opus": ("opus", ["-c:a", "libopus", "-b:a", "64k", "-application", "audio"]),
    "m4a": ("ipod", ["-c:a", "aac", "-b:a", "128k"]),
}


def get_format(fmt_id):
    f = _FORMAT_BY_ID.get(str(fmt_id or "").strip().lower())
    if not f:
        raise ValueError(f"Unknown format '{fmt_id}'. Choose one of: {', '.join(_FORMAT_BY_ID)}.")
    return f


def check_sample_rate(value):
    """Accept None / '' (keep the native rate) or one of SAMPLE_RATES."""
    if value in (None, "", 0, "0"):
        return None
    try:
        sr = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"Sample rate must be one of {', '.join(map(str, SAMPLE_RATES))}.")
    if sr not in SAMPLE_RATES:
        raise ValueError(f"Sample rate {sr} is not offered. Choose one of {', '.join(map(str, SAMPLE_RATES))}.")
    return sr


def find_ffmpeg():
    return os.environ.get("VOICE_CLONER_FFMPEG") or shutil.which("ffmpeg")


def ffmpeg_available():
    return bool(find_ffmpeg())


# ═════════════════════════ WAV I/O ═════════════════════════


def _clean_text(s, limit=200):
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()[:limit]


def read_wav(path):
    """Read a WAV (PCM 8/16/24/32, float32/64, WAVE_FORMAT_EXTENSIBLE) → (mono float32, sample_rate)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if len(raw) < 12 or raw[:4] not in (b"RIFF", b"RF64") or raw[8:12] != b"WAVE":
        raise ValueError("Not a WAV file.")
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(raw):
        cid = raw[pos:pos + 4]
        size = struct.unpack("<I", raw[pos + 4:pos + 8])[0]
        body = pos + 8
        if cid == b"fmt ":
            fmt = raw[body:body + size]
        elif cid == b"data":
            end = len(raw) if size == 0xFFFFFFFF or body + size > len(raw) else body + size
            data = raw[body:end]
            break
        pos = body + size + (size & 1)
    if fmt is None or data is None or len(fmt) < 16:
        raise ValueError("Damaged WAV file (missing fmt or data chunk).")
    tag, ch, sr, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag == 0xFFFE and len(fmt) >= 26:
        tag = struct.unpack("<H", fmt[24:26])[0]
    ch = max(int(ch), 1)
    if tag == 1:
        if bits == 8:
            x = (np.frombuffer(data, np.uint8).astype(np.float32) - 128.0) / 128.0
        elif bits == 16:
            n = len(data) // 2
            x = np.frombuffer(data[:n * 2], "<i2").astype(np.float32) / 32768.0
        elif bits == 24:
            n = len(data) // 3
            b = np.frombuffer(data[:n * 3], np.uint8).reshape(-1, 3).astype(np.int32)
            v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
            v = np.where(v & 0x800000, v - 0x1000000, v)
            x = v.astype(np.float32) / 8388608.0
        elif bits == 32:
            n = len(data) // 4
            x = (np.frombuffer(data[:n * 4], "<i4").astype(np.float64) / 2147483648.0).astype(np.float32)
        else:
            raise ValueError(f"Unsupported PCM bit depth: {bits}.")
    elif tag == 3:
        if bits == 32:
            x = np.frombuffer(data[:len(data) // 4 * 4], "<f4").astype(np.float32)
        elif bits == 64:
            x = np.frombuffer(data[:len(data) // 8 * 8], "<f8").astype(np.float32)
        else:
            raise ValueError(f"Unsupported float bit depth: {bits}.")
    else:
        raise ValueError(f"Unsupported WAV encoding (format tag {tag}).")
    if ch > 1:
        x = x[:len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return np.nan_to_num(x).astype(np.float32), int(sr)


def _info_chunk(info):
    """LIST/INFO chunk. Every WAV this module writes is generated speech, so ICMT always carries the AI-generated notice
    and ISFT the app name + version (see disclosure.py)."""
    info = dict(info or {})
    info["comment"] = disclosure.comment(info.get("voice") or info.get("artist"))
    info["software"] = disclosure.software()
    ids = {"title": b"INAM", "artist": b"IART", "comment": b"ICMT", "language": b"ILNG", "software": b"ISFT"}
    body = b"INFO"
    for key, cid in ids.items():
        val = _clean_text(info.get(key) or (info.get("voice") if key == "artist" else None))
        if not val:
            continue
        payload = val.encode("utf-8", "replace") + b"\x00"
        if len(payload) & 1:
            payload += b"\x00"
        body += cid + struct.pack("<I", len(payload)) + payload
    return b"LIST" + struct.pack("<I", len(body)) + body if len(body) > 4 else b""


def wav_bytes(audio, sr, subtype="PCM_16", info=None):
    """Encode mono float audio as WAV bytes. subtype: PCM_16 | PCM_24 | FLOAT. ``info``: title/artist/comment/language."""
    x = np.nan_to_num(np.asarray(audio, dtype=np.float32).reshape(-1))
    n = len(x)
    if subtype == "PCM_16":
        data = np.round(np.clip(x, -1, 1) * 32767.0).astype("<i2").tobytes(); tag, bits = 1, 16
    elif subtype == "PCM_24":
        v = np.round(np.clip(x, -1, 1) * 8388607.0).astype("<i4")
        data = v.view(np.uint8).reshape(-1, 4)[:, :3].tobytes(); tag, bits = 1, 24
    elif subtype == "FLOAT":
        data = x.astype("<f4").tobytes(); tag, bits = 3, 32
    else:
        raise ValueError(f"Unknown WAV subtype '{subtype}'.")
    sr = int(sr)
    block = bits // 8
    fmt = struct.pack("<HHIIHH", tag, 1, sr, sr * block, block, bits)
    chunks = b"fmt " + struct.pack("<I", len(fmt)) + fmt
    if tag == 3:
        chunks += b"fact" + struct.pack("<II", 4, n)
    chunks += b"data" + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) & 1 else b"")
    chunks += _info_chunk(info)
    if len(chunks) + 4 > 0xFFFFFFFF:
        raise ValueError("Audio is too long for a WAV file.")
    return b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks


def write_wav(path, audio, sr, subtype="PCM_16", info=None):
    with open(path, "wb") as fh:
        fh.write(wav_bytes(audio, sr, subtype, info))
    return path


# ═════════════════════════ resampling, limiting, loudness ═════════════════════════


def resample(audio, sr_in, sr_out):
    sr_in, sr_out = int(sr_in), int(sr_out)
    x = np.asarray(audio, dtype=np.float32)
    if sr_in == sr_out or len(x) == 0:
        return x
    g = math.gcd(sr_in, sr_out)
    return signal.resample_poly(x.astype(np.float64), sr_out // g, sr_in // g).astype(np.float32)


def soft_clip(x, knee=0.9):
    """Transparent below ``knee``; above it a tanh shoulder that approaches (never reaches) 1.0. No wraparound."""
    x = np.nan_to_num(np.asarray(x, dtype=np.float64), nan=0.0, posinf=1.0, neginf=-1.0)
    a = np.abs(x)
    over = a > knee
    if over.any():
        room = 1.0 - knee
        a = np.where(over, knee + room * np.tanh((a - knee) / room), a)
    return (np.sign(x) * np.minimum(a, 0.9999)).astype(np.float32)


def _k_weight_filters(sr):
    """ITU-R BS.1770 K-weighting (high shelf + RLB high-pass) as biquads for any sample rate."""
    G, Q, fc = 3.999843853973347, 0.7071752369554196, 1681.9744509555319
    K = math.tan(math.pi * fc / sr); Vh = 10 ** (G / 20); Vb = Vh ** 0.4996667741545416
    a0 = 1 + K / Q + K * K
    b1 = [(Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0]
    a1 = [1.0, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0]
    Q2, fc2 = 0.5003270373253953, 38.13547087613982
    K = math.tan(math.pi * fc2 / sr)
    a0 = 1 + K / Q2 + K * K
    b2 = [1.0, -2.0, 1.0]
    a2 = [1.0, 2 * (K * K - 1) / a0, (1 - K / Q2 + K * K) / a0]
    return (b1, a1), (b2, a2)


def loudness_lufs(audio, sr):
    """Integrated loudness (BS.1770-4 with absolute + relative gating) of mono audio, in LUFS. -inf for silence."""
    x = np.asarray(audio, dtype=np.float64).reshape(-1)
    if len(x) == 0 or not np.any(x):
        return -math.inf
    for b, a in _k_weight_filters(sr):
        x = signal.lfilter(b, a, x)
    block = int(0.400 * sr)
    if len(x) < block:
        ms = np.array([np.mean(x * x)])
    else:
        step = int(0.100 * sr)
        cs = np.concatenate([[0.0], np.cumsum(x * x)])
        starts = np.arange(0, len(x) - block + 1, step)
        ms = (cs[starts + block] - cs[starts]) / block
    with np.errstate(divide="ignore"):
        lk = -0.691 + 10 * np.log10(np.maximum(ms, 1e-30))
    keep = ms[lk > -70.0]
    if len(keep) == 0:
        return -math.inf
    rel = -0.691 + 10 * math.log10(np.mean(keep)) - 10.0
    keep = ms[lk > max(rel, -70.0)]
    if len(keep) == 0:
        return -math.inf
    return float(-0.691 + 10 * math.log10(np.mean(keep)))


def normalize_loudness(audio, sr, target_lufs=-14.0, ceiling=0.98):
    """Gain to the target integrated loudness (same idea as engine.master), then a soft peak limiter at ``ceiling``.
    Falls back to leaving silence untouched; gain is capped at +30 dB so a near-silent clip is not turned into noise."""
    x = np.nan_to_num(np.asarray(audio, dtype=np.float32))
    loud = loudness_lufs(x, sr)
    if math.isfinite(loud):
        gain_db = float(np.clip(target_lufs - loud, -40.0, 30.0))
        x = x * np.float32(10 ** (gain_db / 20))
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    if peak > ceiling:
        knee = max(0.5, ceiling - 0.08)
        x = soft_clip(x, knee) * np.float32(min(1.0, ceiling / 0.9999))
    return x.astype(np.float32)


def fade_out(x, sr, ms=20):
    n = min(len(x), int(sr * ms / 1000))
    if n > 1:
        x = x.copy(); x[-n:] *= np.linspace(1, 0, n, dtype=np.float32)
    return x


# ═════════════════════════ effects (numpy / scipy) ═════════════════════════


def _p(lo, hi, default, label):
    return {"min": lo, "max": hi, "default": default, "label": label}


EFFECTS = {
    "gain": {"db": _p(-24.0, 24.0, 0.0, "Gain (dB)")},
    "highpass": {"freq": _p(20.0, 2000.0, 80.0, "Cut-off (Hz)")},
    "lowpass": {"freq": _p(1000.0, 20000.0, 12000.0, "Cut-off (Hz)")},
    "pitch": {"semitones": _p(-12.0, 12.0, 0.0, "Pitch (semitones)")},
    "reverb": {"room": _p(0.0, 1.0, 0.5, "Room size"), "damping": _p(0.0, 1.0, 0.5, "Damping"),
               "wet": _p(0.0, 1.0, 0.25, "Wet level")},
    "delay": {"time_ms": _p(20.0, 1000.0, 300.0, "Time (ms)"), "feedback": _p(0.0, 0.9, 0.35, "Feedback"),
              "mix": _p(0.0, 1.0, 0.3, "Mix")},
    "chorus": {"rate": _p(0.1, 5.0, 0.8, "Rate (Hz)"), "depth_ms": _p(0.0, 10.0, 3.0, "Depth (ms)"),
               "mix": _p(0.0, 1.0, 0.4, "Mix")},
    "compressor": {"threshold_db": _p(-60.0, 0.0, -20.0, "Threshold (dB)"), "ratio": _p(1.0, 20.0, 3.0, "Ratio"),
                   "attack_ms": _p(1.0, 200.0, 10.0, "Attack (ms)"), "release_ms": _p(10.0, 2000.0, 150.0, "Release (ms)"),
                   "makeup_db": _p(0.0, 24.0, 0.0, "Make-up gain (dB)")},
    "eq_tilt": {"warmth_db": _p(-12.0, 12.0, 0.0, "Warmth — low shelf (dB)"),
                "brightness_db": _p(-12.0, 12.0, 0.0, "Brightness — high shelf (dB)")},
}
EFFECT_LABELS = {"gain": "Gain", "highpass": "High-pass", "lowpass": "Low-pass", "pitch": "Pitch shift",
                 "reverb": "Reverb", "delay": "Echo / delay", "chorus": "Chorus", "compressor": "Compressor",
                 "eq_tilt": "Warmth / brightness"}


def normalize_chain(chain):
    """Validate a chain of ``{type, params}`` → clean list. Clamps params to range, fills defaults,
    raises ValueError (plain English) for anything malformed or unknown."""
    if chain is None:
        return []
    if not isinstance(chain, (list, tuple)):
        raise ValueError("The effects chain must be a list.")
    if len(chain) > MAX_CHAIN_LEN:
        raise ValueError(f"Too many effects (max {MAX_CHAIN_LEN}).")
    out = []
    for i, step in enumerate(chain, 1):
        if not isinstance(step, dict):
            raise ValueError(f"Effect #{i} must be an object like {{\"type\": \"reverb\", \"params\": {{}}}}.")
        name = step.get("type")
        if not isinstance(name, str) or name not in EFFECTS:
            raise ValueError(f"Unknown effect '{name}'. Available: {', '.join(EFFECTS)}.")
        params = step.get("params", {})
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise ValueError(f"Parameters for '{name}' must be an object.")
        spec = EFFECTS[name]
        unknown = [k for k in params if k not in spec]
        if unknown:
            raise ValueError(f"Effect '{name}' has no parameter '{unknown[0]}'. Valid: {', '.join(spec)}.")
        clean = {}
        for key, s in spec.items():
            v = params.get(key, s["default"])
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(f"Parameter '{key}' of '{name}' must be a finite number.")
            clean[key] = float(min(max(v, s["min"]), s["max"]))
        if step.get("enabled", True) is False:
            continue
        out.append({"type": name, "params": clean})
    return out


def _blockwise_feedback(x, D, fb):
    """y[n] = x[n] + fb * y[n-D], computed D samples at a time (vectorised)."""
    y = np.zeros(len(x), dtype=np.float64)
    for s in range(0, len(x), D):
        blk = x[s:s + D].astype(np.float64)
        if s:
            prev = y[s - D:s - D + len(blk)]
            blk = blk + fb * prev
        y[s:s + len(blk)] = blk
    return y


def fx_gain(x, sr, db=0.0):
    return x * np.float32(10 ** (db / 20))


def fx_highpass(x, sr, freq=80.0):
    f = min(freq, 0.45 * sr)
    return signal.sosfilt(signal.butter(4, f, "highpass", fs=sr, output="sos"), x).astype(np.float32)


def fx_lowpass(x, sr, freq=12000.0):
    f = min(freq, 0.45 * sr)
    return signal.sosfilt(signal.butter(4, f, "lowpass", fs=sr, output="sos"), x).astype(np.float32)


def _pv_stretch(x, stretch, n_fft=2048):
    """Phase-vocoder time stretch with identity phase locking (Laroche & Dolson): the output is ``stretch`` times as long
    and the pitch is unchanged. Bins around each spectral peak keep their phase relation to that peak, which avoids the
    'phasiness' / amplitude collapse of a plain vocoder on sustained tones and voiced speech."""
    L = len(x)
    hs = n_fft // 4
    ha = hs / stretch
    win = np.hanning(n_fft + 1)[:-1]
    xp = np.concatenate([np.zeros(n_fft), x.astype(np.float64), np.zeros(n_fft + int(ha) + 1)])
    K = int((len(xp) - n_fft) / ha) + 1
    B = n_fft // 2 + 1
    omega = 2 * np.pi * np.arange(B) / n_fft
    bins = np.arange(B)
    idx = np.arange(n_fft)
    out = np.zeros((K - 1) * hs + n_fft)
    norm = np.zeros_like(out)
    w2 = win * win
    prev_ph = prev_out = None
    prev_pos = 0
    chunk = 128
    for k0 in range(0, K, chunk):
        ks = np.arange(k0, min(K, k0 + chunk))
        pos = np.round(ks * ha).astype(np.int64)
        spec = np.fft.rfft(xp[pos[:, None] + idx] * win, axis=1)
        mag, ph = np.abs(spec), np.angle(spec)
        out_ph = np.empty_like(ph)
        for j in range(len(ks)):
            if prev_ph is None:
                out_ph[j] = ph[j]
            else:
                dt = max(int(pos[j] - prev_pos), 1)
                d = ph[j] - prev_ph - omega * dt
                d -= 2 * np.pi * np.round(d / (2 * np.pi))
                adv = (omega + d / dt) * hs                                   # phase advance per synthesis hop
                m = mag[j]
                pk = np.nonzero((m[2:-2] > m[1:-3]) & (m[2:-2] > m[3:-1]) & (m[2:-2] > m[:-4]) & (m[2:-2] > m[4:]))[0] + 2
                if len(pk) == 0:
                    out_ph[j] = prev_out + adv
                else:
                    owner = np.searchsorted((pk[:-1] + pk[1:]) / 2.0, bins) if len(pk) > 1 else np.zeros(B, np.int64)
                    rot = prev_out[pk] + adv[pk] - ph[j][pk]
                    out_ph[j] = ph[j] + rot[owner]
            prev_ph, prev_out, prev_pos = ph[j], out_ph[j], pos[j]
        frames = np.fft.irfft(mag * np.exp(1j * out_ph), n=n_fft, axis=1) * win
        for j, k in enumerate(ks):
            s0 = k * hs
            out[s0:s0 + n_fft] += frames[j]
            norm[s0:s0 + n_fft] += w2
    out = out / np.maximum(norm, 1e-3)
    start = int(round(n_fft * stretch))
    return out[start:start + int(round(L * stretch))]


def fx_pitch(x, sr, semitones=0.0):
    """Pitch shift that keeps the duration: phase-vocoder stretch by r, then resample by 1/r."""
    if abs(semitones) < 1e-3 or len(x) < 4096:
        return x
    L = len(x)
    r = Fraction(2 ** (semitones / 12.0)).limit_denominator(200)
    p, q = r.numerator, r.denominator                       # r = p / q
    stretched = _pv_stretch(x, p / q)
    y = signal.resample_poly(stretched, q, p)               # length ≈ L, pitch × r
    if len(y) < L:
        y = np.pad(y, (0, L - len(y)))
    return y[:L].astype(np.float32)


_COMBS = (1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617)
_ALLPASS = (556, 441, 341, 225)


def _damped_comb(x, D, fb, damp):
    n = len(x)
    b = np.zeros(n, dtype=np.float64)
    o = np.zeros(n, dtype=np.float64)
    zi = np.zeros(1)
    for s in range(0, n, D):
        e = min(n, s + D)
        if s:
            o[s:e] = b[s - D:e - D]
        f, zi = signal.lfilter([1 - damp], [1, -damp], o[s:e], zi=zi)
        b[s:e] = x[s:e] + fb * f
    return o


def _allpass(x, D, g=0.5):
    n = len(x)
    b = np.zeros(n, dtype=np.float64)
    y = np.zeros(n, dtype=np.float64)
    for s in range(0, n, D):
        e = min(n, s + D)
        prev = b[s - D:e - D] if s else np.zeros(e - s)
        y[s:e] = -x[s:e] + prev
        b[s:e] = x[s:e] + g * prev
    return y


def fx_reverb(x, sr, room=0.5, damping=0.5, wet=0.25):
    """Freeverb-style: 8 damped parallel combs → 4 series all-passes. Output level is matched to the dry RMS at wet=1."""
    if wet <= 0 or len(x) == 0:
        return x
    scale = sr / 44100.0
    fb, damp = 0.7 + 0.28 * room, 0.4 * damping
    xd = x.astype(np.float64)
    acc = np.zeros(len(xd))
    for c in _COMBS:
        acc += _damped_comb(xd, max(8, int(c * scale)), fb, damp)
    acc /= len(_COMBS)
    for a in _ALLPASS:
        acc = _allpass(acc, max(8, int(a * scale)))
    rms_d, rms_r = float(np.sqrt(np.mean(xd ** 2))), float(np.sqrt(np.mean(acc ** 2)))
    if rms_r > 1e-12:
        acc *= min(rms_d / rms_r, 50.0)
    return ((1 - wet) * xd + wet * acc).astype(np.float32)


def fx_delay(x, sr, time_ms=300.0, feedback=0.35, mix=0.3):
    if mix <= 0 or len(x) == 0:
        return x
    D = max(1, int(sr * time_ms / 1000))
    y = _blockwise_feedback(x, D, feedback)
    echo = np.zeros(len(x))
    if D < len(x):
        echo[D:] = y[:-D]
    return (x + mix * echo).astype(np.float32)


def fx_chorus(x, sr, rate=0.8, depth_ms=3.0, mix=0.4):
    if mix <= 0 or depth_ms <= 0 or len(x) == 0:
        return x
    n = np.arange(len(x))
    base = 12.0 + depth_ms
    wet = np.zeros(len(x))
    for phase in (0.0, np.pi / 2):
        d = (base + depth_ms * np.sin(2 * np.pi * rate * n / sr + phase)) * sr / 1000.0
        wet += np.interp(np.maximum(n - d, 0.0), n, x.astype(np.float64))
    wet /= 2
    return ((1 - mix) * x + mix * wet).astype(np.float32)


def fx_compressor(x, sr, threshold_db=-20.0, ratio=3.0, attack_ms=10.0, release_ms=150.0, makeup_db=0.0):
    """Feed-forward peak compressor with a short look-ahead; the gain computer runs at a 2 kHz control rate and is interpolated."""
    n = len(x)
    if n == 0:
        return x
    block = max(1, int(sr / 2000))
    nb = -(-n // block)
    pad = np.zeros(nb * block, dtype=np.float32); pad[:n] = np.abs(x)
    level = 20 * np.log10(np.maximum(pad.reshape(nb, block).max(axis=1), 1e-9))
    target = -np.maximum(level - threshold_db, 0.0) * (1 - 1 / ratio)       # gain reduction in dB (≤ 0)
    rate = sr / block
    ca, cr = math.exp(-1 / (attack_ms * 1e-3 * rate)), math.exp(-1 / (release_ms * 1e-3 * rate))
    g = np.empty(nb); cur = 0.0
    for i, t in enumerate(target.tolist()):
        c = ca if t < cur else cr
        cur = c * cur + (1 - c) * t
        g[i] = cur
    look = min(attack_ms, 5.0) * 1e-3 * sr                      # short look-ahead: gain starts falling before the peak arrives
    centers = (np.arange(nb) + 0.5) * block - look
    gain = np.interp(np.arange(n), centers, g + makeup_db)
    return (x * (10 ** (gain / 20))).astype(np.float32)


def _shelf(sr, f0, gain_db, high):
    """RBJ shelving biquad (S = 1)."""
    A = 10 ** (gain_db / 40); w = 2 * math.pi * min(f0, 0.45 * sr) / sr
    cw, sw = math.cos(w), math.sin(w)
    alpha = sw / 2 * math.sqrt(2.0)
    s = 2 * math.sqrt(A) * alpha
    if high:
        b0, b1, b2 = A * ((A + 1) + (A - 1) * cw + s), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - s)
        a0, a1, a2 = (A + 1) - (A - 1) * cw + s, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - s
    else:
        b0, b1, b2 = A * ((A + 1) - (A - 1) * cw + s), 2 * A * ((A - 1) - (A + 1) * cw), A * ((A + 1) - (A - 1) * cw - s)
        a0, a1, a2 = (A + 1) + (A - 1) * cw + s, -2 * ((A - 1) + (A + 1) * cw), (A + 1) + (A - 1) * cw - s
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]])


def fx_eq_tilt(x, sr, warmth_db=0.0, brightness_db=0.0):
    y = x
    if abs(warmth_db) > 1e-3:
        y = signal.sosfilt(_shelf(sr, 200.0, warmth_db, high=False), y)
    if abs(brightness_db) > 1e-3:
        y = signal.sosfilt(_shelf(sr, 4000.0, brightness_db, high=True), y)
    return np.asarray(y, dtype=np.float32)


_FX = {"gain": fx_gain, "highpass": fx_highpass, "lowpass": fx_lowpass, "pitch": fx_pitch, "reverb": fx_reverb,
       "delay": fx_delay, "chorus": fx_chorus, "compressor": fx_compressor, "eq_tilt": fx_eq_tilt}
_FX_KEYS = {"gain": ("db",), "highpass": ("freq",), "lowpass": ("freq",), "pitch": ("semitones",),
            "reverb": ("room", "damping", "wet"), "delay": ("time_ms", "feedback", "mix"),
            "chorus": ("rate", "depth_ms", "mix"),
            "compressor": ("threshold_db", "ratio", "attack_ms", "release_ms", "makeup_db"),
            "eq_tilt": ("warmth_db", "brightness_db")}


def _tail_seconds(chain):
    t = 0.0
    for s in chain:
        p = s["params"]
        if s["type"] == "reverb" and p["wet"] > 0:
            t = max(t, 0.6 + 2.4 * p["room"])
        elif s["type"] == "delay" and p["mix"] > 0:
            fb = p["feedback"]
            reps = 1 if fb < 0.05 else min(10, math.ceil(math.log(1e-3) / math.log(fb)))
            t = max(t, reps * p["time_ms"] / 1000.0)
    return min(t, 4.0)


def apply_chain(audio, sr, chain):
    """Run ``chain`` over mono audio → float32 in [-1, 1] (soft-clipped, never wrapped). Reverb / delay lengthen the
    output by their tail (trailing near-silence is trimmed). Invalid chains raise ValueError."""
    chain = normalize_chain(chain)
    x = np.nan_to_num(np.asarray(audio, dtype=np.float32).reshape(-1))
    n0 = len(x)
    if not chain or n0 == 0:
        return soft_clip(x)
    tail = int(_tail_seconds(chain) * sr)
    if tail:
        x = np.concatenate([x, np.zeros(tail, np.float32)])
    for step in chain:
        fn = _FX[step["type"]]
        x = np.asarray(fn(x, sr, **{k: step["params"][k] for k in _FX_KEYS[step["type"]]}), dtype=np.float32)
        x = np.nan_to_num(x)
    if tail:
        loud = np.nonzero(np.abs(x) > 1e-4)[0]
        end = max(n0, int(loud[-1]) + 1 if len(loud) else n0)
        x = x[:end]
        x = fade_out(x, sr, 30) if end > n0 else x
    return soft_clip(x)


# ═════════════════════════ presets ═════════════════════════


def _c(t, **params):
    return {"type": t, "params": params}


_BUILTIN_RAW = {
    "Robotic": [_c("pitch", semitones=-1), _c("delay", time_ms=12, feedback=0.65, mix=0.7), _c("highpass", freq=180),
                _c("lowpass", freq=5500), _c("compressor", threshold_db=-24, ratio=6)],
    "Radio": [_c("highpass", freq=450), _c("lowpass", freq=3200), _c("compressor", threshold_db=-22, ratio=5, makeup_db=5),
              _c("eq_tilt", brightness_db=3)],
    "Echo Chamber": [_c("reverb", room=0.85, damping=0.35, wet=0.35), _c("delay", time_ms=340, feedback=0.45, mix=0.4)],
    "Deep Voice": [_c("pitch", semitones=-4), _c("eq_tilt", warmth_db=4, brightness_db=-2), _c("compressor")],
    "Warm Narrator": [_c("highpass", freq=70), _c("eq_tilt", warmth_db=3, brightness_db=-1),
                      _c("compressor", threshold_db=-24, ratio=2.5, makeup_db=2), _c("reverb", room=0.25, damping=0.6, wet=0.07)],
    "Podcast Clean": [_c("highpass", freq=80), _c("compressor", threshold_db=-22, ratio=3, attack_ms=8, release_ms=120, makeup_db=3),
                      _c("eq_tilt", warmth_db=1, brightness_db=2)],
}
PRESETS = {name: normalize_chain(chain) for name, chain in _BUILTIN_RAW.items()}
MAX_CUSTOM_PRESETS = 100
_PRESET_LOCK = threading.Lock()


def _preset_file(home):
    return os.path.join(home, "effects_presets.json")


def _load_custom(home):
    try:
        with open(_preset_file(home), encoding="utf-8") as fh:
            data = json.load(fh)
        raw = data.get("presets", data) if isinstance(data, dict) else {}
        out = {}
        for name, chain in raw.items():
            try:
                out[str(name)] = normalize_chain(chain)
            except ValueError:
                continue
        return out
    except (OSError, ValueError):
        return {}


def _save_custom(home, presets):
    path = _preset_file(home)
    os.makedirs(home, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".presets-", suffix=".tmp", dir=home)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"presets": presets}, fh, ensure_ascii=False, indent=1)
            fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise


def clean_preset_name(name):
    n = _clean_text(name, 200)
    if not n or len(n) > 40:
        raise ValueError("Preset names must be 1 to 40 characters.")
    return n


def _is_builtin(name):
    return name.casefold() in {b.casefold() for b in PRESETS}


def list_presets(home):
    out = [{"name": n, "builtin": True, "chain": c} for n, c in PRESETS.items()]
    out += [{"name": n, "builtin": False, "chain": c} for n, c in sorted(_load_custom(home).items(), key=lambda kv: kv[0].casefold())]
    return out


def get_preset_chain(home, name):
    name = _clean_text(name, 200)
    for n, c in PRESETS.items():
        if n.casefold() == name.casefold():
            return [dict(s, params=dict(s["params"])) for s in c]
    custom = _load_custom(home)
    if name in custom:
        return custom[name]
    raise KeyError(name)


def save_preset(home, name, chain):
    name = clean_preset_name(name)
    if _is_builtin(name):
        raise ValueError(f"'{name}' is a built-in preset and cannot be replaced. Pick another name.")
    chain = normalize_chain(chain)
    if not chain:
        raise ValueError("A preset needs at least one effect.")
    with _PRESET_LOCK:
        custom = _load_custom(home)
        if name not in custom and len(custom) >= MAX_CUSTOM_PRESETS:
            raise ValueError(f"You can keep at most {MAX_CUSTOM_PRESETS} custom presets.")
        custom[name] = chain
        _save_custom(home, custom)
    return {"name": name, "builtin": False, "chain": chain}


def delete_preset(home, name):
    name = _clean_text(name, 200)
    if _is_builtin(name):
        raise ValueError("Built-in presets cannot be deleted.")
    with _PRESET_LOCK:
        custom = _load_custom(home)
        if name not in custom:
            raise KeyError(name)
        del custom[name]
        _save_custom(home, custom)


# ═════════════════════════ encoding ═════════════════════════


def _tags(meta):
    meta = meta or {}
    tags = {"title": meta.get("title"), "artist": meta.get("voice") or meta.get("artist"),
            "language": meta.get("language"), "comment": disclosure.comment(meta.get("voice") or meta.get("artist"))}
    return {k: _clean_text(v) for k, v in tags.items() if _clean_text(v)}


def encode_file(audio, sr, fmt_id, dest, *, sample_rate=None, normalize=False, target_lufs=-14.0,
                metadata=None, bit_depth=16):
    """Encode mono float audio to ``dest`` in ``fmt_id``. WAV needs no ffmpeg; the rest pipe raw f32 PCM into ffmpeg's stdin.
    Returns ``{"path", "sample_rate", "format", "bytes"}``. Raises ValueError / FFmpegMissing / EncodeError."""
    fmt = get_format(fmt_id)
    if bit_depth not in BIT_DEPTHS:
        raise ValueError("Bit depth must be 16, 24 or 32 (float).")
    out_sr = check_sample_rate(sample_rate) or int(sr)
    if fmt["id"] == "opus" and out_sr not in OPUS_RATES:
        out_sr = 24000 if out_sr < 32000 else 48000
    x = np.nan_to_num(np.asarray(audio, dtype=np.float32).reshape(-1))
    if len(x) == 0:
        raise ValueError("There is no audio to export.")
    x = resample(x, sr, out_sr)
    if normalize:
        x = normalize_loudness(x, out_sr, target_lufs)
    x = np.clip(x, -1.0, 1.0)
    dest = os.path.abspath(dest)
    tags = _tags(metadata)
    if fmt["id"] == "wav":
        write_wav(dest, x, out_sr, BIT_DEPTHS[bit_depth], tags)
    else:
        ff = find_ffmpeg()
        if not ff:
            raise FFmpegMissing(f"Exporting {fmt['label']} needs ffmpeg, which is not installed on this machine. "
                                "Install ffmpeg (https://ffmpeg.org) or choose WAV.")
        muxer, codec = _FFMPEG_ARGS[fmt["id"]]
        meta_args = []
        for k, v in tags.items():
            if k == "language" and fmt["id"] == "m4a":      # mp4 'language' must be an ISO-639-2 code; keep it readable elsewhere
                continue
            meta_args += ["-metadata", f"{k}={v}"]
        cmd = [ff, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "f32le", "-ar", str(out_sr), "-ac", "1",
               "-i", "pipe:0", "-vn", "-map_metadata", "-1", *meta_args, *codec, "-f", muxer, dest]
        try:
            r = subprocess.run(cmd, input=x.astype("<f4").tobytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=60 + 2 * len(x) / out_sr, shell=False)
        except subprocess.TimeoutExpired:
            raise EncodeError("Encoding took too long and was stopped.")
        except OSError as e:
            raise FFmpegMissing(f"ffmpeg could not be started: {e}")
        if r.returncode != 0 or not os.path.exists(dest):
            msg = r.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["unknown error"]
            raise EncodeError(f"ffmpeg failed to encode {fmt['label']}: {msg[0][:200]}")
        if fmt["id"] == "mp3":
            disclosure.tag_file(dest, tags.get("artist"))       # ID3 COMM + TSSE: AI-generated notice and app version
    return {"path": dest, "sample_rate": out_sr, "format": fmt["id"], "bytes": os.path.getsize(dest)}


# ═════════════════════════ history entries, stems, bundles ═════════════════════════

_STAMP_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})")


def ascii_slug(s, limit=40, default="part"):
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", str(s or "")).strip("._-_")
    return (s[:limit].strip("._-") or default)


def safe_arcname(name, default="file"):
    """A zip member name that cannot escape the extraction folder: a single flat, ASCII-safe path component."""
    base = os.path.basename(str(name or "").replace("\\", "/"))
    base = re.sub(r"[^\w.\- ]+", "_", base, flags=re.ASCII).strip(" .")
    return (base[:100] or default).lstrip(".") or default


def load_entry(history_dir, stamp):
    """(wav_path, meta dict) of a history entry; FileNotFoundError when the WAV is missing."""
    wav = os.path.join(history_dir, f"{stamp}.wav")
    if not os.path.isfile(wav):
        raise FileNotFoundError(stamp)
    meta = {}
    try:
        with open(os.path.join(history_dir, f"{stamp}.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        meta = m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        pass
    return wav, meta


def valid_spans(spans, n_sentences=None, duration=None):
    """Return spans as [(a, b)] if well-formed, else None. Never invents or repairs spans."""
    if not isinstance(spans, (list, tuple)) or not spans:
        return None
    out = []
    for s in spans:
        if not isinstance(s, (list, tuple)) or len(s) != 2:
            return None
        try:
            a, b = float(s[0]), float(s[1])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(a) and math.isfinite(b)) or a < 0 or b <= a:
            return None
        if duration is not None and a > duration + 0.05:
            return None
        out.append((a, b))
    if n_sentences is not None and len(out) != n_sentences:
        return None
    return out


def slice_stems(audio, sr, spans):
    stems = []
    for a, b in spans:
        seg = np.array(audio[int(a * sr):int(math.ceil(b * sr))], dtype=np.float32)
        if len(seg) < 2:
            continue
        f = min(len(seg) // 2, int(0.004 * sr))
        if f > 1:
            seg[:f] *= np.linspace(0, 1, f, dtype=np.float32); seg[-f:] *= np.linspace(1, 0, f, dtype=np.float32)
        stems.append(seg)
    return stems


def _created_iso(stamp, meta, wav):
    if meta.get("created"):
        return str(meta["created"])
    m = _STAMP_RE.match(stamp)
    try:
        if m:
            return _dt.datetime(*map(int, m.groups())).isoformat(timespec="seconds")
    except ValueError:
        pass
    return _dt.datetime.fromtimestamp(os.path.getmtime(wav)).isoformat(timespec="seconds")


def build_bundle(stamp, formats, stems, srt, *, history_dir, spans=None, sample_rate=None, normalize=False, tmp_dir=None):
    """Zip of one history entry: the mix in each format, ``.srt``, per-sentence stems (only from real stored spans) and
    ``info.json``. Returns the zip path (inside ``tmp_dir`` or a new temp dir the caller must delete)."""
    wav, meta = load_entry(history_dir, stamp)
    fmts = []
    for f in (formats or ["wav"]):
        f = get_format(f)["id"]
        if f not in fmts:
            fmts.append(f)
    if any(f != "wav" for f in fmts) and not ffmpeg_available():
        raise FFmpegMissing(f"Bundling {', '.join(f for f in fmts if f != 'wav')} needs ffmpeg, which is not installed. Choose WAV only.")
    sr_out = check_sample_rate(sample_rate)
    audio, sr = read_wav(wav)
    title = _clean_text(meta.get("title"), 80)
    base = ascii_slug(title, 50, default=stamp)
    own_tmp = tmp_dir is None
    work = tmp_dir or tempfile.mkdtemp(prefix="vc_bundle_")
    zpath = os.path.join(work, f"{ascii_slug(stamp, 60, 'bundle')}-bundle.zip")
    sentences = meta.get("sentences") if isinstance(meta.get("sentences"), list) else None
    use_spans = valid_spans(spans if spans is not None else meta.get("spans"),
                            len(sentences) if sentences else None, len(audio) / sr)
    stems_info = {"requested": bool(stems), "included": False, "count": 0}
    names = set()

    def unique(n):
        stem, ext = os.path.splitext(n); i, cand = 1, n
        while cand in names:
            i += 1; cand = f"{stem}-{i}{ext}"
        names.add(cand); return cand

    try:
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            tags = {"title": meta.get("title"), "voice": meta.get("voice"), "language": meta.get("language")}
            for f in fmts:
                part = os.path.join(work, f"mix.{get_format(f)['ext']}")
                encode_file(audio, sr, f, part, sample_rate=sr_out, normalize=normalize, metadata=tags)
                z.write(part, unique(safe_arcname(f"{base}.{get_format(f)['ext']}")))
                os.unlink(part)
            if srt:
                p = os.path.join(history_dir, f"{stamp}.srt")
                if os.path.isfile(p):
                    z.write(p, unique(safe_arcname(f"{base}.srt")))
            if stems:
                if not use_spans:
                    stems_info["reason"] = ("No sentence timings were saved with this take (they only exist while the take is open "
                                            "in the studio), so per-sentence stems cannot be cut from the mix.")
                else:
                    pieces = slice_stems(audio, sr, use_spans)
                    for i, seg in enumerate(pieces, 1):
                        text = sentences[i - 1] if sentences and i - 1 < len(sentences) else ""
                        seg_w = resample(seg, sr, sr_out) if sr_out else seg
                        z.writestr(unique(f"stems/{i:02d}-{ascii_slug(text, 30)}.wav"),
                                   wav_bytes(seg_w, sr_out or sr, "PCM_16", {"voice": meta.get("voice")}))
                    stems_info.update(included=True, count=len(pieces))
            info = {"stamp": stamp, "title": meta.get("title", ""), "voice": meta.get("voice"), "language": meta.get("language"),
                    "duration": round(len(audio) / sr, 2), "effects": meta.get("effects") or [], "parent": meta.get("parent"),
                    "created": _created_iso(stamp, meta, wav), "formats": fmts, "sample_rate": sr_out or sr,
                    "normalized": bool(normalize), "sentences": len(sentences) if sentences else None, "stems": stems_info}
            z.writestr("info.json", json.dumps(info, ensure_ascii=False, indent=2))
    except BaseException:
        if own_tmp:
            shutil.rmtree(work, ignore_errors=True)
        raise
    return zpath
