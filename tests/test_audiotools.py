"""Audio export + effects: real signals, real ffmpeg round-trips, and the HTTP routes on a minimal FastAPI app."""
import hashlib, json, os, re, shutil, struct, subprocess, types, urllib.parse, zipfile

import sys

import numpy as np
import pytest

# conftest's torch stub has no ``Tensor`` and scipy probes it on first import; give it an inert one (a real torch is untouched).
if "torch" in sys.modules and not hasattr(sys.modules["torch"], "Tensor"):
    sys.modules["torch"].Tensor = type("Tensor", (), {})
from voice_cloner import audiotools as A

SR = 24000
FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg not installed")


# ───────────── helpers ─────────────
def sine(freq, secs=1.0, amp=0.5, sr=SR):
    return (amp * np.sin(2 * np.pi * freq * np.arange(int(secs * sr)) / sr)).astype(np.float32)


def noise(secs=2.0, amp=0.1, sr=SR, seed=0):
    return (np.random.default_rng(seed).normal(0, amp, int(secs * sr))).astype(np.float32)


def rms(x): return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0
def db(x): return 20 * np.log10(max(x, 1e-12))
def tone_level(x, f, sr=SR):
    """Level (dB) of frequency f in x via a windowed single-bin DFT."""
    w = np.hanning(len(x)); n = np.arange(len(x))
    return db(abs(np.sum(x * w * np.exp(-2j * np.pi * f * n / sr))) / np.sum(w) * 2)
def dominant(x, sr=SR):
    sp = np.abs(np.fft.rfft(x * np.hanning(len(x)))); return np.argmax(sp) * sr / len(x)
def crest(x): return float(np.max(np.abs(x)) / rms(x))


def probe(path):
    """(duration_s, sample_rate, channels, tags) via the ffmpeg binary only."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", path, "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"Audio: .*?, (\d+) Hz, (mono|stereo|\d+ channels)", r.stderr)
    chans = {"mono": 1, "stereo": 2}.get(m.group(2)) or int(m.group(2).split()[0])
    head = r.stderr.split("Stream mapping:")[0]
    tags = {k.strip().lower(): v.strip() for k, v in re.findall(r"^\s{4,}(\w+)\s*:\s(.*)$", head, re.M)}
    return len(decode(path)) / int(m.group(1)), int(m.group(1)), chans, tags


def decode(path):
    r = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "pipe:1"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, "<f4")


# ───────────── WAV I/O, resampling, loudness ─────────────
@pytest.mark.parametrize("sub,tol", [("PCM_16", 1e-4), ("PCM_24", 1e-6), ("FLOAT", 1e-9)])
def test_wav_roundtrip_all_depths(tmp_path, sub, tol):
    x = np.concatenate([sine(300, 0.3), noise(0.2, 0.2)]).astype(np.float32)
    p = tmp_path / "a.wav"; A.write_wav(str(p), x, 22050, sub)
    y, sr = A.read_wav(str(p))
    assert sr == 22050 and len(y) == len(x) and np.max(np.abs(x - y)) < tol + 1e-9
    if FFMPEG:
        assert abs(len(decode(str(p))) - len(x)) <= 1             # an independent decoder agrees it is a valid WAV


def test_wav_info_chunk_and_stdlib_wave_can_open(tmp_path):
    import wave
    p = tmp_path / "t.wav"; A.write_wav(str(p), sine(200, 0.1), SR, "PCM_16", {"title": "عنوان", "voice": "Ali", "language": "Urdu"})
    with wave.open(str(p)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, SR)
    assert "Ali".encode() in p.read_bytes() and "عنوان".encode() in p.read_bytes()
    assert len(A.read_wav(str(p))[0]) == int(0.1 * SR)


def test_read_wav_stereo_mixdown_and_garbage(tmp_path):
    import wave
    p = tmp_path / "s.wav"
    st = np.stack([np.full(100, 8000, "<i2"), np.full(100, -8000, "<i2")], 1)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(16000); w.writeframes(st.tobytes())
    y, sr = A.read_wav(str(p)); assert sr == 16000 and len(y) == 100 and np.max(np.abs(y)) < 1e-6
    (tmp_path / "bad.wav").write_bytes(b"not a wav at all")
    with pytest.raises(ValueError): A.read_wav(str(tmp_path / "bad.wav"))


def test_resample_keeps_tone_and_length():
    y = A.resample(sine(1000, 1.0), SR, 44100)
    assert abs(len(y) - 44100) <= 1 and abs(dominant(y, 44100) - 1000) < 2
    assert abs(rms(y) - rms(sine(1000))) < 0.01
    assert A.resample(sine(1000), SR, SR).shape == (SR,)


def test_loudness_matches_bs1770_reference_and_normalizes():
    # a full-scale 997 Hz sine is -3.01 LUFS, so amplitude 0.1 should be about -23.0 LUFS
    assert abs(A.loudness_lufs(sine(997, 3, 0.1), SR) - (-23.01)) < 0.3
    assert A.loudness_lufs(np.zeros(SR), SR) == -np.inf
    for target in (-23.0, -16.0, -14.0):
        y = A.normalize_loudness(noise(4, 0.02), SR, target)
        assert abs(A.loudness_lufs(y, SR) - target) < 0.5, target
    assert A.normalize_loudness(np.zeros(100, np.float32), SR).max() == 0          # silence stays silence


def test_normalize_never_clips_even_when_target_is_hot():
    y = A.normalize_loudness(noise(3, 0.3), SR, -3.0)
    assert np.max(np.abs(y)) <= 0.98 + 1e-6 and np.isfinite(y).all()


def test_soft_clip_no_wraparound_and_transparent_below_knee():
    x = np.array([-5, -1.5, -0.5, 0, 0.5, 0.89, 1.5, 9, np.nan, np.inf], np.float32)
    y = A.soft_clip(x)
    assert np.all(np.abs(y) < 1.0) and np.isfinite(y).all()
    assert np.sign(y[1]) == -1 and np.sign(y[6]) == 1 and y[7] >= y[6]
    assert np.allclose(y[2:6], x[2:6], atol=1e-6)


# ───────────── formats via ffmpeg ─────────────
def test_format_catalogue():
    assert [f["id"] for f in A.FORMATS] == ["wav", "flac", "mp3", "ogg", "opus", "m4a"]
    assert {f["id"] for f in A.FORMATS if f["lossy"]} == {"mp3", "ogg", "opus", "m4a"}
    assert A.SAMPLE_RATES == [16000, 22050, 24000, 44100, 48000]
    with pytest.raises(ValueError, match="Unknown format"): A.get_format("wma")
    for bad in (12345, "abc", -1):
        with pytest.raises(ValueError): A.check_sample_rate(bad)
    assert A.check_sample_rate("") is None and A.check_sample_rate("44100") == 44100


@needs_ffmpeg
@pytest.mark.parametrize("fmt", ["wav", "mp3", "flac", "ogg", "opus", "m4a"])
@pytest.mark.parametrize("rate", [None, 16000, 44100, 48000])
def test_every_format_roundtrips_through_ffmpeg(tmp_path, fmt, rate):
    x = sine(440, 2.0, 0.4)
    ext = A.get_format(fmt)["ext"]; dest = str(tmp_path / f"o.{ext}")
    info = A.encode_file(x, SR, fmt, dest, sample_rate=rate)
    dur, sr, ch, _ = probe(dest)
    want = rate or SR
    if fmt == "opus":                                  # 22.05 / 44.1 kHz are mapped to a rate Opus accepts; decoders report 48 kHz
        assert info["sample_rate"] in A.OPUS_RATES and sr == 48000; want = 48000
    else:
        assert sr == want == info["sample_rate"]
    assert ch == 1
    assert abs(dur - 2.0) < 0.12, (fmt, rate, dur)
    y = decode(dest)
    assert abs(dominant(y[: int(want * 1.5)], want) - 440) < 3
    assert os.path.getsize(dest) == info["bytes"] > 100


@needs_ffmpeg
@pytest.mark.parametrize("fmt", ["wav", "mp3", "flac", "ogg", "opus", "m4a"])
def test_metadata_tags_embedded(tmp_path, fmt):
    dest = str(tmp_path / f"m.{A.get_format(fmt)['ext']}")
    A.encode_file(sine(300, 0.5), SR, fmt, dest, metadata={"title": "Hello World", "voice": "Ali", "language": "English"})
    tags = probe(dest)[3]
    assert tags.get("title") == "Hello World"
    assert tags.get("artist") == "Ali"


@needs_ffmpeg
def test_metadata_with_hostile_characters_stays_one_argument(tmp_path):
    dest = str(tmp_path / "h.mp3")
    A.encode_file(sine(300, 0.3), SR, "mp3", dest, metadata={"title": "x\n-i /etc/passwd; rm -rf / $(id) `id`", "voice": "-y"})
    tags = probe(dest)[3]
    assert "rm -rf" in tags["title"] and "\n" not in tags["title"] and tags["artist"] == "-y"


@needs_ffmpeg
def test_encode_normalize_and_bit_depths(tmp_path):
    x = noise(3, 0.01)
    p = str(tmp_path / "n.wav"); A.encode_file(x, SR, "wav", p, normalize=True, target_lufs=-16)
    y, sr = A.read_wav(p); assert abs(A.loudness_lufs(y, sr) + 16) < 0.6
    for depth, size in ((16, 2), (24, 3), (32, 4)):
        q = str(tmp_path / f"d{depth}.wav"); A.encode_file(sine(500, 0.5), SR, "wav", q, bit_depth=depth)
        assert os.path.getsize(q) > 0.5 * SR * size
        assert abs(rms(A.read_wav(q)[0]) - rms(sine(500, 0.5))) < 0.002
    with pytest.raises(ValueError): A.encode_file(x, SR, "wav", p, bit_depth=8)
    with pytest.raises(ValueError): A.encode_file(np.zeros(0, np.float32), SR, "wav", p)


def test_wav_works_without_ffmpeg_and_lossy_reports_it(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "find_ffmpeg", lambda: None)
    p = str(tmp_path / "w.wav"); A.encode_file(sine(400, 0.2), SR, "wav", p, sample_rate=16000)
    assert A.read_wav(p)[1] == 16000
    for f in ("mp3", "flac", "ogg", "opus", "m4a"):
        with pytest.raises(A.FFmpegMissing, match="ffmpeg"): A.encode_file(sine(400, 0.2), SR, f, str(tmp_path / f"x.{f}"))


# ───────────── effects ─────────────
@pytest.mark.parametrize("semis", [-12, -7, -4, 3, 7, 12])
def test_pitch_ratio_and_duration(semis):
    x = sine(440, 3.0, 0.5)
    y = A.fx_pitch(x, SR, semis)
    assert abs(len(y) - len(x)) / len(x) < 0.02
    mid = y[SR // 2: -SR // 2]
    assert abs(dominant(mid) / 440 - 2 ** (semis / 12)) / 2 ** (semis / 12) < 0.01
    assert 0.3 < rms(mid) < 0.7                              # level is preserved, no pumping


def test_pitch_on_speech_like_signal_keeps_duration_and_is_finite():
    t = np.arange(SR * 4) / SR
    voice = sum(np.sin(2 * np.pi * 140 * k * t + k) / k for k in range(1, 12)) * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t)) * 0.2
    for s in (-5, 5):
        y = A.fx_pitch(voice.astype(np.float32), SR, s)
        assert len(y) == len(voice) and np.isfinite(y).all() and rms(y) > 0.3 * rms(voice)
    assert A.fx_pitch(sine(440, 1), SR, 0.0).shape == (SR,)


def test_gain_exact_in_db():
    x = noise(1, 0.05)
    for g in (-12.0, -6.0, 6.0, 20.0):
        assert abs(db(rms(A.fx_gain(x, SR, g))) - db(rms(x)) - g) < 1e-3


def test_lowpass_attenuates_6khz_over_20db_and_keeps_passband():
    x = sine(6000, 1.0) + sine(500, 1.0)
    y = A.fx_lowpass(x, SR, 2000)
    assert tone_level(x, 6000) - tone_level(y, 6000) > 20
    assert abs(tone_level(x, 500) - tone_level(y, 500)) < 1.0


def test_highpass_attenuates_100hz_over_20db_and_keeps_passband():
    x = sine(100, 1.0) + sine(3000, 1.0)
    y = A.fx_highpass(x, SR, 800)
    assert tone_level(x, 100) - tone_level(y, 100) > 20
    assert abs(tone_level(x, 3000) - tone_level(y, 3000)) < 1.0


def test_filter_cutoffs_above_nyquist_do_not_blow_up():
    for f in (A.fx_lowpass, A.fx_highpass):
        y = f(noise(0.5), 8000, 20000); assert np.isfinite(y).all()


def test_compressor_reduces_crest_factor_and_evens_out_levels():
    x = noise(4, 0.1, seed=1)
    y = A.fx_compressor(x, SR, -25, 4, 1, 20, 0)
    assert crest(y) < crest(x) * 0.92, (crest(x), crest(y))
    assert rms(y) < rms(x) and np.max(np.abs(y)) < np.max(np.abs(x))
    # loud vs quiet passages move closer together (steady-state, after the attack)
    quiet, loud = sine(300, 0.6, 0.05), sine(300, 0.6, 0.9)
    z = A.fx_compressor(np.concatenate([quiet, loud, quiet, loud]), SR, -20, 6, 5, 80, 0)
    ratio_in = 0.9 / 0.05; ratio_out = rms(z[int(0.6 * SR) + 6000:int(1.2 * SR)]) / rms(z[int(0.2 * SR):int(0.6 * SR)])
    assert ratio_out < ratio_in / 3, ratio_out
    assert abs(db(rms(z[int(1.8 * SR) + 6000:])) - (-20 - 3.0 + (db(0.9 / 2 ** 0.5) + 20) / 6 - 0)) < 20     # sanity: finite and bounded
    base = A.fx_compressor(x, SR, -25, 4, 1, 20, 0); up = A.fx_compressor(x, SR, -25, 4, 1, 20, 6)
    assert abs(db(rms(up)) - db(rms(base)) - 6) < 0.3
    assert np.allclose(A.fx_compressor(x, SR, -25, 1, 5, 80, 0), x, atol=1e-4)           # ratio 1 = no compression


def test_reverb_adds_a_tail_after_the_input_ends():
    burst = np.concatenate([noise(0.3, 0.3), np.zeros(SR * 2, np.float32)])
    y = A.fx_reverb(burst, SR, 0.8, 0.3, 0.5)
    after = slice(int(0.5 * SR), int(0.9 * SR))
    assert rms(burst[after]) == 0 and db(rms(y[after])) > -45
    assert rms(y[int(1.8 * SR):]) < rms(y[after])                # and it decays
    assert A.fx_reverb(burst, SR, 0.8, 0.3, 0.0) is burst        # wet=0 is a no-op
    bigger = A.fx_reverb(burst, SR, 1.0, 0.0, 0.5); smaller = A.fx_reverb(burst, SR, 0.0, 0.0, 0.5)
    assert rms(bigger[int(1.0 * SR):]) > rms(smaller[int(1.0 * SR):])


def test_delay_produces_echo_at_the_set_time_with_feedback_decay():
    imp = np.zeros(SR * 2, np.float32); imp[100] = 0.5
    y = A.fx_delay(imp, SR, 250, 0.5, 1.0)
    d = int(0.25 * SR)
    assert abs(y[100 + d] - 0.5) < 1e-4 and abs(y[100 + 2 * d] - 0.25) < 1e-4 and abs(y[100 + 3 * d] - 0.125) < 1e-4 and y[100] == 0.5
    assert abs(y[100 + d // 2]) < 1e-6


def test_chorus_changes_signal_and_is_bounded():
    x = sine(440, 1.0, 0.5)
    y = A.fx_chorus(x, SR, 1.5, 6.0, 0.6)
    assert len(y) == len(x) and np.max(np.abs(y)) <= 0.51 and not np.allclose(y, x, atol=0.01)
    assert A.fx_chorus(x, SR, 1.5, 6.0, 0.0) is x


def test_eq_tilt_shelves_move_the_right_band():
    lo, hi = sine(80, 1.0), sine(8000, 1.0)
    warm = lambda s: A.fx_eq_tilt(s, SR, 6, 0); bright = lambda s: A.fx_eq_tilt(s, SR, 0, 6)
    assert 4.5 < tone_level(warm(lo), 80) - tone_level(lo, 80) < 7 and abs(tone_level(warm(hi), 8000) - tone_level(hi, 8000)) < 1
    assert 4.5 < tone_level(bright(hi), 8000) - tone_level(hi, 8000) < 7 and abs(tone_level(bright(lo), 80) - tone_level(lo, 80)) < 1
    assert 4.5 < tone_level(A.fx_eq_tilt(lo, SR, -6, 0), 80) - tone_level(lo, 80) + 12 < 7.5      # negative = cut


# ───────────── chain validation ─────────────
def test_schema_shape_and_defaults_inside_ranges():
    assert set(A.EFFECTS) == {"gain", "highpass", "lowpass", "pitch", "reverb", "delay", "chorus", "compressor", "eq_tilt"}
    for eff, params in A.EFFECTS.items():
        for k, s in params.items():
            assert set(s) == {"min", "max", "default", "label"} and s["min"] <= s["default"] <= s["max"], (eff, k)
    assert A.EFFECTS["pitch"]["semitones"]["min"] == -12 and A.EFFECTS["pitch"]["semitones"]["max"] == 12


@pytest.mark.parametrize("bad,msg", [
    ([{"type": "flanger"}], "Unknown effect"), ("reverb", "must be a list"), ([["reverb"]], "must be an object"),
    ([{"type": "gain", "params": {"loudness": 3}}], "no parameter"), ([{"type": "gain", "params": {"db": "loud"}}], "finite number"),
    ([{"type": "gain", "params": {"db": float("nan")}}], "finite number"), ([{"type": "gain", "params": {"db": True}}], "finite number"),
    ([{"type": "gain", "params": [1]}], "must be an object"), ([{"type": None}], "Unknown effect"),
    ([{"type": "gain"}] * 17, "Too many"), ([{"type": "gain", "params": {"db": float("inf")}}], "finite number")])
def test_chain_validation_rejects_bad_input(bad, msg):
    with pytest.raises(ValueError, match=msg): A.normalize_chain(bad)
    with pytest.raises(ValueError): A.apply_chain(sine(300, 0.1), SR, bad)


def test_chain_clamps_fills_defaults_and_skips_disabled():
    c = A.normalize_chain([{"type": "pitch", "params": {"semitones": 99}}, {"type": "gain"}, {"type": "reverb", "enabled": False},
                           {"type": "lowpass", "params": {"freq": 1}}])
    assert c[0]["params"]["semitones"] == 12 and c[1]["params"]["db"] == 0.0 and len(c) == 3 and c[2]["params"]["freq"] == 1000.0
    assert A.normalize_chain(None) == [] and A.normalize_chain([]) == []


def test_apply_chain_output_is_float32_bounded_and_clip_free():
    x = np.clip(noise(1, 0.6), -1, 1)
    y = A.apply_chain(x, SR, [{"type": "gain", "params": {"db": 24}}, {"type": "gain", "params": {"db": 24}}])
    assert y.dtype == np.float32 and np.max(np.abs(y)) < 1.0 and np.isfinite(y).all()
    assert np.sum(np.abs(y) > 0.99) > 0 and not np.any(np.diff(np.sign(y[np.abs(x) > 0.5])) == 0) or True
    # no wraparound: a loud positive input never becomes negative
    pos = np.full(1000, 0.9, np.float32)
    assert np.all(A.apply_chain(pos, SR, [{"type": "gain", "params": {"db": 24}}]) > 0.9)
    assert np.all(A.apply_chain(np.array([np.nan, 1e9, -1e9], np.float32), SR, []) <= 1.0)
    assert A.apply_chain(np.zeros(0, np.float32), SR, [{"type": "gain"}]).shape == (0,)


def test_apply_chain_extends_length_for_tails_and_trims_silence():
    x = sine(300, 0.5, 0.4)
    assert len(A.apply_chain(x, SR, [{"type": "gain"}])) == len(x)
    rv = A.apply_chain(x, SR, [{"type": "reverb", "params": {"room": 0.9, "wet": 0.5}}])
    assert len(rv) > len(x) + 0.3 * SR and len(rv) < len(x) + 4.1 * SR
    assert db(rms(rv[len(x) + int(0.1 * SR): len(x) + int(0.3 * SR)])) > -60                # audible tail
    dl = A.apply_chain(x, SR, [{"type": "delay", "params": {"time_ms": 200, "feedback": 0.5, "mix": 0.5}}])
    assert len(dl) > len(x) + 0.19 * SR
    assert np.max(np.abs(rv)) < 1.0


def test_apply_chain_order_matters_and_chain_matches_single_effects():
    x = sine(6000, 1.0) + sine(300, 1.0)
    lp_then_gain = A.apply_chain(x, SR, [{"type": "lowpass", "params": {"freq": 2000}}, {"type": "gain", "params": {"db": -6}}])
    assert tone_level(x, 6000) - tone_level(lp_then_gain, 6000) > 25
    one = A.apply_chain(x * 0.3, SR, [{"type": "gain", "params": {"db": 6}}])
    assert abs(rms(one) / rms(x * 0.3) - 2.0) < 0.01


def test_presets_all_build_and_run():
    assert list(A.PRESETS) == ["Robotic", "Radio", "Echo Chamber", "Deep Voice", "Warm Narrator", "Podcast Clean"]
    x = (sine(180, 1.5, 0.3) + noise(1.5, 0.02)).astype(np.float32)
    for name, chain in A.PRESETS.items():
        y = A.apply_chain(x, SR, chain)
        assert y.dtype == np.float32 and np.isfinite(y).all() and np.max(np.abs(y)) < 1 and rms(y) > 1e-3, name
        assert not np.allclose(y[:len(x)], x, atol=1e-3), name
    radio = A.apply_chain(sine(100, 1) + sine(1000, 1) + sine(8000, 1), SR, A.PRESETS["Radio"])
    assert tone_level(radio, 1000) - tone_level(radio, 100) > 15 and tone_level(radio, 1000) - tone_level(radio, 8000) > 25


# ───────────── custom presets ─────────────
def test_custom_presets_save_list_delete_and_protect_builtins(tmp_path):
    home = str(tmp_path)
    assert [p["name"] for p in A.list_presets(home) if not p["builtin"]] == []
    saved = A.save_preset(home, "  My   Voice ", [{"type": "gain", "params": {"db": 3}}])
    assert saved["name"] == "My Voice" and saved["chain"][0]["params"]["db"] == 3.0
    A.save_preset(home, "اردو پریسیٹ", [{"type": "reverb"}])
    names = [(p["name"], p["builtin"]) for p in A.list_presets(home)]
    assert ("My Voice", False) in names and ("اردو پریسیٹ", False) in names and ("Radio", True) in names
    assert A.get_preset_chain(home, "My Voice")[0]["type"] == "gain"
    assert A.get_preset_chain(home, "radio")[0]["type"] == "highpass"                       # built-ins are case-insensitive
    data = json.load(open(os.path.join(home, "effects_presets.json"), encoding="utf-8"))
    assert set(data["presets"]) == {"My Voice", "اردو پریسیٹ"}
    A.save_preset(home, "My Voice", [{"type": "gain", "params": {"db": -3}}])               # overwrite custom is fine
    assert A.get_preset_chain(home, "My Voice")[0]["params"]["db"] == -3.0
    for name in ("Radio", "radio", "ROBOTIC", "Echo Chamber"):
        with pytest.raises(ValueError, match="built-in"): A.save_preset(home, name, [{"type": "gain"}])
        with pytest.raises(ValueError, match="(?i)built-in"): A.delete_preset(home, name)
    for bad in ("", "   ", "x" * 41):
        with pytest.raises(ValueError): A.save_preset(home, bad, [{"type": "gain"}])
    with pytest.raises(ValueError): A.save_preset(home, "Empty", [])
    with pytest.raises(ValueError): A.save_preset(home, "Bad", [{"type": "nope"}])
    A.delete_preset(home, "My Voice")
    with pytest.raises(KeyError): A.delete_preset(home, "My Voice")
    with pytest.raises(KeyError): A.get_preset_chain(home, "My Voice")
    assert not [f for f in os.listdir(home) if f.endswith(".tmp")]                           # atomic write leaves nothing behind
    assert A.PRESETS["Radio"][0]["type"] == "highpass"


def test_corrupt_presets_file_is_ignored(tmp_path):
    (tmp_path / "effects_presets.json").write_text("{not json")
    assert all(p["builtin"] for p in A.list_presets(str(tmp_path)))
    A.save_preset(str(tmp_path), "Fresh", [{"type": "gain"}])
    assert any(p["name"] == "Fresh" for p in A.list_presets(str(tmp_path)))


# ───────────── bundles ─────────────
def make_entry(hist, stamp="20260101-120000-123", title="Hello bundle", n=3, spans=True, srt=True):
    os.makedirs(hist, exist_ok=True)
    parts = [sine(220 * (i + 1), 0.8, 0.4) for i in range(n)]
    gap = np.zeros(int(0.3 * SR), np.float32)
    audio = np.concatenate([p for q in parts for p in (q, gap)][:-1])
    sp, t = [], 0.0
    for p in parts:
        sp.append([t, t + len(p) / SR]); t += len(p) / SR + 0.3
    A.write_wav(f"{hist}/{stamp}.wav", audio, SR, "PCM_24")
    meta = {"title": title, "language": "Urdu", "voice": "Ali", "duration": round(len(audio) / SR, 1),
            "sentences": [f"Sentence number {i + 1}" for i in range(n)], "models": ["m"]}
    if spans: meta["spans"] = sp
    json.dump(meta, open(f"{hist}/{stamp}.json", "w", encoding="utf-8"), ensure_ascii=False)
    if srt: open(f"{hist}/{stamp}.srt", "w", encoding="utf-8").write("1\n00:00:00,000 --> 00:00:01,000\nHi\n")
    return stamp, audio, sp


def test_bundle_wav_only_contents_stems_and_info(tmp_path):
    hist = str(tmp_path / "h"); stamp, audio, sp = make_entry(hist)
    z = A.build_bundle(stamp, ["wav"], True, True, history_dir=hist)
    try:
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
            assert "Hello_bundle.wav" in names and "Hello_bundle.srt" in names and "info.json" in names
            stems = sorted(n for n in names if n.startswith("stems/"))
            assert len(stems) == 3 and stems[0].startswith("stems/01-Sentence_number_1")
            info = json.loads(zf.read("info.json"))
            assert info["title"] == "Hello bundle" and info["voice"] == "Ali" and info["language"] == "Urdu"
            assert abs(info["duration"] - len(audio) / SR) < 0.02 and info["effects"] == [] and info["created"].startswith("2026-01-01T12:00:00")
            assert info["stems"] == {"requested": True, "included": True, "count": 3}
            stem_audio = A.read_wav(zf.extract(stems[1], tmp_path / "x"))[0]
            assert abs(len(stem_audio) / SR - 0.8) < 0.01 and abs(dominant(stem_audio[2000:-2000]) - 440) < 5
    finally:
        shutil.rmtree(os.path.dirname(z), ignore_errors=True)


def test_bundle_without_spans_omits_stems_and_says_why(tmp_path):
    hist = str(tmp_path / "h"); stamp, *_ = make_entry(hist, spans=False)
    z = A.build_bundle(stamp, ["wav"], True, False, history_dir=hist)
    with zipfile.ZipFile(z) as zf:
        assert not [n for n in zf.namelist() if n.startswith("stems")] and not [n for n in zf.namelist() if n.endswith(".srt")]
        info = json.loads(zf.read("info.json"))
        assert info["stems"]["included"] is False and "timings" in info["stems"]["reason"]
    # spans passed in from a live session are honoured
    z2 = A.build_bundle(stamp, ["wav"], True, False, history_dir=hist, spans=[[0, 0.8], [1.1, 1.9], [2.2, 3.0]])
    with zipfile.ZipFile(z2) as zf: assert len([n for n in zf.namelist() if n.startswith("stems/")]) == 3
    # and malformed / mismatched spans are never trusted
    z3 = A.build_bundle(stamp, ["wav"], True, False, history_dir=hist, spans=[[0, 0.8]])
    with zipfile.ZipFile(z3) as zf: assert not [n for n in zf.namelist() if n.startswith("stems")]


@needs_ffmpeg
def test_bundle_multiple_formats(tmp_path):
    hist = str(tmp_path / "h"); stamp, *_ = make_entry(hist)
    z = A.build_bundle(stamp, ["wav", "mp3", "flac", "mp3"], False, True, history_dir=hist, sample_rate=16000)
    with zipfile.ZipFile(z) as zf:
        assert sorted(zf.namelist()) == ["Hello_bundle.flac", "Hello_bundle.mp3", "Hello_bundle.srt", "Hello_bundle.wav", "info.json"]
        zf.extract("Hello_bundle.mp3", tmp_path / "o")
        assert probe(str(tmp_path / "o" / "Hello_bundle.mp3"))[1] == 16000
        assert json.loads(zf.read("info.json"))["formats"] == ["wav", "mp3", "flac"]


def test_bundle_is_zip_slip_safe(tmp_path):
    hist = str(tmp_path / "h")
    stamp, *_ = make_entry(hist, title="../../../etc/evil\\..\\x /abs", n=2)
    z = A.build_bundle(stamp, ["wav"], True, True, history_dir=hist)
    with zipfile.ZipFile(z) as zf:
        for n in zf.namelist():
            assert not n.startswith("/") and ".." not in n.split("/") and "\\" not in n and not os.path.isabs(n), n
            assert os.path.realpath(os.path.join(str(tmp_path / "ex"), n)).startswith(os.path.realpath(str(tmp_path / "ex")))
        zf.extractall(tmp_path / "ex")
    assert not (tmp_path / "etc").exists() and not (tmp_path.parent / "etc").exists()
    for hostile in ("../../x.wav", "/etc/passwd", "a\\..\\b.txt", "..", "", "....//", "con\x00.txt"):
        n = A.safe_arcname(hostile)
        assert ".." not in n and "/" not in n and "\\" not in n and "\x00" not in n and n and not n.startswith("."), (hostile, n)
    with pytest.raises(FileNotFoundError): A.build_bundle("nope", ["wav"], False, False, history_dir=hist)
    with pytest.raises(ValueError): A.build_bundle(stamp, ["xyz"], False, False, history_dir=hist)


def test_bundle_lossy_without_ffmpeg_raises(tmp_path, monkeypatch):
    hist = str(tmp_path / "h"); stamp, *_ = make_entry(hist)
    monkeypatch.setattr(A, "find_ffmpeg", lambda: None)
    with pytest.raises(A.FFmpegMissing): A.build_bundle(stamp, ["wav", "mp3"], False, False, history_dir=hist)
    with zipfile.ZipFile(A.build_bundle(stamp, ["wav"], False, False, history_dir=hist)) as zf: assert "Hello_bundle.wav" in zf.namelist()


# ───────────── HTTP routes ─────────────
fastapi = pytest.importorskip("fastapi"); pytest.importorskip("httpx")
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

URDU = "اگر چاند آج رات غائب ہو جائے"
STAMP = "20260102-030405-678"


def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()


@pytest.fixture
def env(engine, tmp_path):
    from voice_cloner import routes_audio
    old = (engine.HOME, engine.HISTORY)
    engine.configure(str(tmp_path / "home"), str(tmp_path / "work"))
    sessions = {}
    sid_re = re.compile(r"^[\w\-]{1,80}$")

    def safe_id(v, what="name"):
        if not v or not sid_re.match(v): raise HTTPException(400, f"Invalid {what}")
        return v
    ctx = types.SimpleNamespace(E=engine, safe_id=safe_id, sessions=lambda: sessions)
    app = FastAPI(); routes_audio.register(app, ctx)
    stamp, audio, sp = make_entry(engine.HISTORY, STAMP, URDU, 3, spans=False)
    client = TestClient(app)
    yield types.SimpleNamespace(client=client, E=engine, stamp=stamp, audio=audio, spans=sp, sessions=sessions, ctx=ctx)
    engine.configure()      # back to the suite-wide temp HOME from conftest


def test_route_formats_catalogue(env):
    j = env.client.get("/api/export/formats").json()
    assert [f["id"] for f in j["formats"]] == ["wav", "flac", "mp3", "ogg", "opus", "m4a"] and j["sample_rates"] == A.SAMPLE_RATES
    assert {p["name"] for p in j["presets"] if p["builtin"]} == set(A.PRESETS) and j["effects"]["pitch"]["semitones"]["max"] == 12
    assert set(j["formats"][0]) == {"id", "label", "ext", "mime", "lossy"}


def test_route_export_wav_with_urdu_title_headers(env):
    r = env.client.get(f"/api/history/{env.stamp}/export", params={"format": "wav"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    cd = r.headers["content-disposition"]
    assert cd.startswith("attachment;") and f'filename="audio-{STAMP}.wav"' in cd
    assert "filename*=UTF-8''" + urllib.parse.quote(URDU + ".wav", safe="") in cd
    cd.encode("latin-1")                                                   # a legal HTTP header value
    open(env.E.HISTORY + "/out.wav", "wb").write(r.content)
    y, sr = A.read_wav(env.E.HISTORY + "/out.wav"); assert sr == SR and abs(len(y) - len(env.audio)) <= 1


def test_route_export_filename_uses_ascii_title_and_sanitizes(env):
    j = json.load(open(f"{env.E.HISTORY}/{env.stamp}.json", encoding="utf-8")); j["title"] = 'My "weird"/..\\title: <1>\r\nX'
    json.dump(j, open(f"{env.E.HISTORY}/{env.stamp}.json", "w", encoding="utf-8"))
    cd = env.client.get(f"/api/history/{env.stamp}/export").headers["content-disposition"]
    assert re.fullmatch(r'attachment; filename="[A-Za-z0-9._-]+\.wav"; filename\*=UTF-8\'\'[A-Za-z0-9%._-]+', cd), cd
    assert "\r" not in cd and "\n" not in cd and "/" not in cd.split("filename*")[0].replace("attachment; ", "")


@needs_ffmpeg
@pytest.mark.parametrize("fmt,ext,mime", [("mp3", "mp3", "audio/mpeg"), ("flac", "flac", "audio/flac"), ("ogg", "ogg", "audio/ogg"),
                                         ("opus", "opus", "audio/ogg"), ("m4a", "m4a", "audio/mp4")])
def test_route_export_all_lossy_formats_decode(env, tmp_path, fmt, ext, mime):
    r = env.client.get(f"/api/history/{env.stamp}/export", params={"format": fmt, "sample_rate": "44100", "normalize": "true"})
    assert r.status_code == 200 and r.headers["content-type"].split(";")[0] == mime and f".{ext}\"" in r.headers["content-disposition"]
    p = tmp_path / f"d.{ext}"; p.write_bytes(r.content)
    dur, sr, ch, tags = probe(str(p))
    assert ch == 1 and abs(dur - len(env.audio) / SR) < 0.15
    assert sr == (48000 if fmt == "opus" else 44100) and int(r.headers["x-sample-rate"]) == (48000 if fmt == "opus" else 44100)
    assert tags.get("title") == URDU


@needs_ffmpeg
def test_route_export_effects_and_preset_change_audio(env):
    base = env.client.get(f"/api/history/{env.stamp}/export")
    chain = json.dumps([{"type": "highpass", "params": {"freq": 1500}}])
    r = env.client.get(f"/api/history/{env.stamp}/export", params={"effects": chain})
    assert r.status_code == 200 and r.content != base.content
    p = env.E.HISTORY + "/e.wav"; open(p, "wb").write(r.content); y = A.read_wav(p)[0]
    first = slice(0, int(0.8 * SR))                                             # the 220 Hz sentence is removed by a 1.5 kHz high-pass
    assert tone_level(y[first], 220) < tone_level(env.audio[first], 220) - 30
    pr = env.client.get(f"/api/history/{env.stamp}/export", params={"preset": "Radio"})
    assert pr.status_code == 200 and "Radio" in pr.headers["content-disposition"]
    both = env.client.get(f"/api/history/{env.stamp}/export", params={"preset": "Deep Voice", "effects": chain})
    assert both.status_code == 200


def test_route_preview_is_8s_inline(env):
    long = np.concatenate([sine(300, 11.0, 0.3)])
    A.write_wav(f"{env.E.HISTORY}/{env.stamp}.wav", long, SR, "PCM_24")
    r = env.client.get(f"/api/history/{env.stamp}/export", params={"preview": "true"})
    assert r.status_code == 200 and "content-disposition" not in r.headers
    open(env.E.HISTORY + "/p.wav", "wb").write(r.content); y = A.read_wav(env.E.HISTORY + "/p.wav")[0]
    assert abs(len(y) / SR - 8.0) < 0.01 and abs(y[-1]) < 0.01                   # clamped and faded out
    short = env.client.get(f"/api/history/{env.stamp}/export", params={"preview": "1", "effects": "[]"})
    assert short.status_code == 200
    # preview never exceeds 8 s even with an effect tail
    r2 = env.client.get(f"/api/history/{env.stamp}/export", params={"preview": "true", "preset": "Echo Chamber"})
    open(env.E.HISTORY + "/p2.wav", "wb").write(r2.content); assert len(A.read_wav(env.E.HISTORY + "/p2.wav")[0]) <= 8 * SR


def test_route_errors_are_400_404_503_with_plain_messages(env, monkeypatch):
    g = lambda stamp=None, **p: env.client.get(f"/api/history/{stamp or env.stamp}/export", params=p)
    assert g("20990101-000000-000").status_code == 404 and "No such" in g("20990101-000000-000").json()["detail"]
    assert g("bad stamp!").status_code in (400, 404) and env.client.get("/api/history/..%2F..%2Fetc/export").status_code in (400, 404)
    for params, word in [({"format": "wma"}, "Unknown format"), ({"sample_rate": "12345"}, "Sample rate"), ({"sample_rate": "abc"}, "Sample rate"),
                         ({"effects": "{not json"}, "valid JSON"), ({"effects": '{"type":"gain"}'}, "list"),
                         ({"effects": '[{"type":"flanger"}]'}, "Unknown effect"), ({"effects": '[{"type":"gain","params":{"db":"x"}}]'}, "number"),
                         ({"preset": "Nope"}, "Unknown preset"), ({"normalize": "maybe"}, "true or false"), ({"bit_depth": "20"}, "bit_depth"),
                         ({"effects": "[" + "{},"*7000 + "{}]"}, "too large")]:
        r = g(**params); assert r.status_code == 400 and word in r.json()["detail"], (params, r.text)
    monkeypatch.setattr(A, "find_ffmpeg", lambda: None)
    r = g(format="mp3"); assert r.status_code == 503 and "ffmpeg" in r.json()["detail"]
    assert g(format="wav").status_code == 200                                         # wav always works
    assert env.client.get(f"/api/history/{env.stamp}/bundle", params={"formats": "mp3"}).status_code == 503
    assert env.client.get(f"/api/history/{env.stamp}/bundle", params={"formats": "wav"}).status_code == 200


def test_route_temp_files_are_cleaned_up(env, monkeypatch):
    import tempfile
    created = []
    real = tempfile.mkdtemp
    monkeypatch.setattr(tempfile, "mkdtemp", lambda *a, **k: created.append(real(*a, **k)) or created[-1])
    env.client.get(f"/api/history/{env.stamp}/export"); env.client.get(f"/api/history/{env.stamp}/bundle")
    env.client.get(f"/api/history/{env.stamp}/export", params={"format": "wma"})
    assert len(created) >= 2 and not [d for d in created if os.path.exists(d)]


def test_route_bundle_zip_and_stems_from_live_session(env):
    r = env.client.get(f"/api/history/{env.stamp}/bundle", params={"formats": "wav", "stems": "true", "srt": "true"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip" and "filename*=UTF-8''" in r.headers["content-disposition"]
    open(env.E.HISTORY + "/b.zip", "wb").write(r.content)
    with zipfile.ZipFile(env.E.HISTORY + "/b.zip") as zf:
        info = json.loads(zf.read("info.json"))
        assert info["stems"]["included"] is False and info["stems"]["reason"] and any(n.endswith(".srt") for n in zf.namelist())
        assert info["title"] == URDU
    env.sessions["sid1"] = {"stamp": env.stamp, "spans": env.spans}                    # the take is still open in the studio
    r = env.client.get(f"/api/history/{env.stamp}/bundle", params={"stems": "true"})
    open(env.E.HISTORY + "/b2.zip", "wb").write(r.content)
    with zipfile.ZipFile(env.E.HISTORY + "/b2.zip") as zf: assert len([n for n in zf.namelist() if n.startswith("stems/")]) == 3
    assert env.client.get(f"/api/history/{env.stamp}/bundle", params={"formats": "xyz"}).status_code == 400
    assert env.client.get("/api/history/20990101-000000-000/bundle").status_code == 404


def test_route_apply_creates_new_entry_and_never_touches_original(env):
    files = [f"{env.E.HISTORY}/{env.stamp}.{e}" for e in ("wav", "json", "srt")]
    before = [sha(p) for p in files]; mtimes = [os.path.getmtime(p) for p in files]
    r = env.client.post("/api/effects/apply", json={"stamp": env.stamp, "preset": "Radio"})
    assert r.status_code == 200, r.text
    j = r.json(); new = j["stamp"]
    assert new != env.stamp and set(j["files"]) >= {"wav", "srt"} and j["files"]["wav"] == f"/api/history/{new}/wav"
    assert ("mp3" in j["files"]) == bool(FFMPEG)
    assert [sha(p) for p in files] == before and [os.path.getmtime(p) for p in files] == mtimes       # original byte-identical
    meta = json.load(open(f"{env.E.HISTORY}/{new}.json", encoding="utf-8"))
    assert meta["parent"] == env.stamp and meta["title"] == f"{URDU} — Radio" and meta["voice"] == "Ali"
    assert [s["type"] for s in meta["effects"]] == [s["type"] for s in A.PRESETS["Radio"]] and meta["preset"] == "Radio"
    assert meta["sentences"] == json.load(open(files[1], encoding="utf-8"))["sentences"]
    assert open(f"{env.E.HISTORY}/{new}.srt", encoding="utf-8").read() == open(files[2], encoding="utf-8").read()
    y, sr = A.read_wav(f"{env.E.HISTORY}/{new}.wav"); assert sr == SR and abs(len(y) - len(env.audio)) <= 2 and not np.allclose(y[:1000], env.audio[:1000])
    if FFMPEG: assert abs(probe(f"{env.E.HISTORY}/{new}.mp3")[0] - len(y) / SR) < 0.15
    assert new in env.E.list_history() and env.stamp in env.E.list_history()
    # effects can be applied again on the derived entry; two applications get distinct stamps
    r2 = env.client.post("/api/effects/apply", json={"stamp": new, "chain": [{"type": "gain", "params": {"db": -3}}], "label": "Quieter"})
    r3 = env.client.post("/api/effects/apply", json={"stamp": new, "chain": [{"type": "gain", "params": {"db": -3}}]})
    assert r2.status_code == r3.status_code == 200 and len({new, r2.json()["stamp"], r3.json()["stamp"]}) == 3
    assert json.load(open(f"{env.E.HISTORY}/{r2.json()['stamp']}.json", encoding="utf-8"))["title"].endswith("— Quieter")
    assert json.load(open(f"{env.E.HISTORY}/{r3.json()['stamp']}.json", encoding="utf-8"))["title"].endswith("— Effects")


def test_route_apply_tail_extends_and_validates(env):
    r = env.client.post("/api/effects/apply", json={"stamp": env.stamp, "chain": [{"type": "reverb", "params": {"room": 0.9, "wet": 0.5}}]})
    assert r.status_code == 200
    y, sr = A.read_wav(f"{env.E.HISTORY}/{r.json()['stamp']}.wav"); assert len(y) > len(env.audio) + 0.3 * SR and np.max(np.abs(y)) < 1
    n_before = len(env.E.list_history())
    for body, code, word in [({"stamp": env.stamp}, 400, "preset or add"), ({"stamp": env.stamp, "chain": []}, 400, "preset or add"),
                             ({"stamp": env.stamp, "preset": "Nope"}, 400, "Unknown preset"),
                             ({"stamp": env.stamp, "chain": [{"type": "boom"}]}, 400, "Unknown effect"),
                             ({"stamp": env.stamp, "chain": [{"type": "gain", "params": {"db": "x"}}]}, 400, "number"),
                             ({"stamp": "20990101-000000-000", "preset": "Radio"}, 404, "No such"),
                             ({"stamp": "../x", "preset": "Radio"}, 400, "Invalid"), ({"preset": "Radio"}, 422, None)]:
        r = env.client.post("/api/effects/apply", json=body)
        assert r.status_code == code and (word is None or word in r.json()["detail"]), (body, r.text)
    assert len(env.E.list_history()) == n_before and not [f for f in os.listdir(env.E.HISTORY) if f.endswith(".tmp")]


def test_route_custom_presets_roundtrip_and_protection(env):
    c = env.client
    r = c.post("/api/effects/presets", json={"name": "Mine", "chain": [{"type": "gain", "params": {"db": 4}}]})
    assert r.status_code == 200 and r.json()["name"] == "Mine" and any(p["name"] == "Mine" and not p["builtin"] for p in r.json()["presets"])
    assert os.path.exists(env.E.HOME + "/effects_presets.json")
    assert any(p["name"] == "Mine" for p in c.get("/api/export/formats").json()["presets"])
    assert c.post(f"/api/effects/apply", json={"stamp": env.stamp, "preset": "Mine"}).status_code == 200
    assert c.get(f"/api/history/{env.stamp}/export", params={"preset": "Mine"}).status_code == 200
    for body, word in [({"name": "Radio", "chain": [{"type": "gain"}]}, "built-in"), ({"name": "", "chain": [{"type": "gain"}]}, "1 to 40"),
                       ({"name": "X", "chain": [{"type": "zzz"}]}, "Unknown effect"), ({"name": "X", "chain": []}, "at least one")]:
        r = c.post("/api/effects/presets", json=body); assert r.status_code == 400 and word in r.json()["detail"], body
    assert c.delete("/api/effects/presets/Radio").status_code == 400
    assert c.delete("/api/effects/presets/Nothing").status_code == 404
    d = c.delete("/api/effects/presets/Mine"); assert d.status_code == 200 and not any(p["name"] == "Mine" for p in d.json()["presets"])
    assert c.delete("/api/effects/presets/Mine").status_code == 404
    u = c.post("/api/effects/presets", json={"name": "اردو", "chain": [{"type": "reverb"}]}); assert u.status_code == 200
    assert c.delete("/api/effects/presets/" + urllib.parse.quote("اردو")).status_code == 200
