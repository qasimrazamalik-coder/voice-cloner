"""Captures, transcription, voice bundles, bindings and /api/speak, on a minimal app with a fake ctx.
The engine is the real one (conftest stubs the models); the ASR is replaced by a fake that returns known segments."""
import hashlib, io, json, os, shutil, subprocess, tempfile, time, types, wave, zipfile

import numpy as np
import pytest

pytest.importorskip("fastapi"); pytest.importorskip("httpx"); pytest.importorskip("multipart")
from fastapi import FastAPI
from fastapi.testclient import TestClient

FFMPEG = shutil.which("ffmpeg")
SEGS = [(0.0, 1.2, " hello there", -0.2, 0.01), (1.2, 2.5, "second part ", -0.3, 0.02)]


def wav_bytes(seconds=1.0, amp=0.3, sr=24000, channels=1, freq=220):
    n = int(sr * seconds)
    y = (np.sin(2 * np.pi * freq * np.arange(n) / sr) * amp * 32767).astype("<i2")
    if channels == 2: y = np.repeat(y, 2)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(sr); w.writeframes(y.tobytes())
    return buf.getvalue()


def ffmpeg_make(tmp, ext, seconds=1.0, codec=None):
    src = os.path.join(tmp, "src.wav"); open(src, "wb").write(wav_bytes(seconds, sr=44100))
    out = os.path.join(tmp, "out." + ext)
    cmd = [FFMPEG, "-v", "error", "-y", "-i", src] + (["-c:a", codec] if codec else []) + [out]
    subprocess.run(cmd, check=True, timeout=60)
    return open(out, "rb").read()


class FakeJob:
    def __init__(self, i): self.id, self.events, self.cancelled = f"job{i}", [], False
    def emit(self, t, **d): self.events.append({"type": t, **d})
    def finish(self, status, **d): self.events.append({"type": status, **d})
    def check(self): pass


@pytest.fixture
def env(engine, monkeypatch, tmp_path):
    """Fresh storage per test (monkeypatched, so other test modules keep their own HOME)."""
    home = str(tmp_path / "home")
    for attr, sub in (("HOME", ""), ("VOICES", "voices"), ("HISTORY", "history"), ("ADAPTERS", "adapters")):
        p = os.path.join(home, sub) if sub else home
        os.makedirs(p, exist_ok=True); monkeypatch.setattr(engine, attr, p)
    engine.M["asr_failed"] = True
    calls = []
    monkeypatch.setattr(engine, "transcribe_segments", lambda wav, sr, lang=None, **k: (calls.append((len(wav), sr, lang)) or (list(SEGS), lang or "en")))
    return types.SimpleNamespace(E=engine, home=home, asr_calls=calls)


@pytest.fixture
def app_ctx(env):
    from voice_cloner import api, routes_captures
    results = {}

    def submit(kind, fn):
        job = FakeJob(len(results) + 1)
        try: results[job.id] = {"status": "done", "result": fn(job), "kind": kind, "job": job}
        except Exception as e: results[job.id] = {"status": "error", "message": f"{type(e).__name__}: {e}", "kind": kind, "job": job}
        return job

    ctx = types.SimpleNamespace(E=env.E, submit=submit, progress_cb=api.progress_cb, tmp_folder=api.tmp_folder, save_upload=api.save_upload,
                                safe_id=api.safe_id, sessions=lambda: {}, current_sid=lambda: "default",
                                history_path=lambda stamp, ext: f"{env.E.HISTORY}/{stamp}.{ext}", JobCancelled=api.JobCancelled)
    app = FastAPI(); routes_captures.register(app, ctx)
    return TestClient(app), ctx, results


@pytest.fixture
def client(app_ctx): return app_ctx[0]


@pytest.fixture
def jobs(app_ctx): return app_ctx[2]


def run_job(client, jobs, resp):
    assert resp.status_code == 200, resp.text
    return jobs[resp.json()["job_id"]]


def upload(client, data, name="rec.wav", **form):
    return client.post("/api/transcribe", files={"file": (name, data, "application/octet-stream")}, data=form)


def make_capture(client, jobs, data=None, **form):
    data = data or wav_bytes(1.5)
    form.setdefault("save", "true")
    j = run_job(client, jobs, upload(client, data, **form))
    assert j["status"] == "done", j
    return j["result"]


# ───────────── transcription + captures ─────────────
def test_transcribe_wav_saves_capture_with_segments(client, jobs, env):
    j = run_job(client, jobs, upload(client, wav_bytes(2.0), language="Urdu", save="true", source="dictation"))
    r = j["result"]
    assert r["text"] == "hello there second part" and r["language"] == "Urdu" and abs(r["duration"] - 2.0) < 0.05
    assert r["segments"][0] == {"start": 0.0, "end": 1.2, "text": "hello there"}
    assert env.asr_calls[-1][1:] == (24000, "ur")          # 24 kHz mono samples, language code forwarded
    assert any(e["type"] == "progress" for e in j["job"].events)
    cap = client.get(f"/api/captures/{r['id']}").json()
    assert cap["source"] == "dictation" and cap["text"] == r["text"] and cap["favorite"] is False and len(cap["segments"]) == 2
    assert client.get("/api/captures").json()["items"][0]["id"] == r["id"]


def test_transcribe_without_save_stores_nothing(client, jobs, env):
    j = run_job(client, jobs, upload(client, wav_bytes(1.0), language="Auto"))
    assert j["result"]["language"] == "English" and "id" not in j["result"]      # Auto → None to the ASR, detected code → name
    assert env.asr_calls[-1][2] is None
    assert client.get("/api/captures").json()["items"] == []


def test_temp_folder_removed_after_job_and_after_rejection(app_ctx):
    client, ctx, jobs = app_ctx
    folders = []
    orig = ctx.tmp_folder
    ctx.tmp_folder = lambda: folders.append(orig()) or folders[-1]
    run_job(client, jobs, upload(client, wav_bytes(1.0)))
    assert client.post("/api/transcribe", files={"file": ("x.wav", wav_bytes(1, amp=0))}).status_code == 400
    assert len(folders) == 2 and not any(os.path.exists(f) for f in folders)


@pytest.mark.skipif(not FFMPEG, reason="ffmpeg not installed")
@pytest.mark.parametrize("ext,codec", [("webm", "libopus"), ("ogg", "libvorbis"), ("mp3", "libmp3lame"), ("m4a", "aac")])
def test_browser_formats_are_normalised(client, jobs, env, tmp_path, ext, codec):
    data = ffmpeg_make(str(tmp_path), ext, 1.5, codec)
    r = run_job(client, jobs, upload(client, data, name=f"clip.{ext}", save="true", source="mic"))["result"]
    assert client.get(f"/api/captures/{r['id']}").json()["source"] == "mic"
    with wave.open(os.path.join(env.E.HOME, "captures", r["id"] + ".wav")) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 24000, 2)
        assert 1.3 < w.getnframes() / 24000 < 1.8


def test_stereo_44k_wav_is_downmixed_and_resampled(client, jobs, env):
    r = make_capture(client, jobs, wav_bytes(1.0, sr=44100, channels=2))
    with wave.open(os.path.join(env.E.HOME, "captures", r["id"] + ".wav")) as w:
        assert (w.getnchannels(), w.getframerate()) == (1, 24000)


def test_stdlib_wave_fallback_without_ffmpeg(client, jobs, env, monkeypatch):
    from voice_cloner import captures
    monkeypatch.setattr(captures, "_ffmpeg", lambda: None)
    r = make_capture(client, jobs, wav_bytes(1.0, sr=16000, channels=2))
    assert abs(r["duration"] - 1.0) < 0.05
    bad = client.post("/api/transcribe", files={"file": ("x.mp3", b"ID3\x03\x00junk" * 50)})
    assert bad.status_code == 400 and "ffmpeg" in bad.json()["detail"]


def test_list_get_update_favorite_delete_audio(client, jobs, env):
    a = make_capture(client, jobs)["id"]; time.sleep(0.01); b = make_capture(client, jobs)["id"]
    items = client.get("/api/captures").json()["items"]
    assert [i["id"] for i in items][:2] == [b, a]
    assert set(items[0]) == {"id", "created", "duration", "text", "language", "source", "title", "favorite"}
    r = client.put(f"/api/captures/{a}", json={"text": " edited words ", "title": "My clip", "favorite": True})
    assert r.status_code == 200 and r.json()["text"] == "edited words" and r.json()["favorite"] is True
    got = client.get(f"/api/captures/{a}").json()
    assert got["title"] == "My clip" and got["favorite"] is True and got["audio"].endswith("/audio")
    assert client.put(f"/api/captures/{a}", json={"favorite": "maybe"}).status_code == 422
    au = client.get(f"/api/captures/{a}/audio")
    assert au.headers["content-type"] == "audio/wav" and au.content[:4] == b"RIFF"
    assert client.delete(f"/api/captures/{a}").json() == {"ok": True}
    assert client.get(f"/api/captures/{a}").status_code == 404 and client.delete(f"/api/captures/{a}").status_code == 404
    assert client.get(f"/api/captures/{a}/audio").status_code == 404
    assert not os.path.exists(os.path.join(env.E.HOME, "captures", a + ".wav"))


def test_list_is_capped_at_500(env):
    from voice_cloner import captures
    d = captures.root()
    for i in range(520):
        json.dump({"id": f"x{i:04d}", "created": "2026-01-01T00:00:00.000Z", "text": "", "source": "upload"}, open(f"{d}/x{i:04d}.json", "w"))
    items = captures.list_all()
    assert len(items) == 500 and items[0]["id"] == "x0519"


@pytest.mark.parametrize("bad", ["..", "../x", "..%2Fx", "a b", "x" * 70, "%2e%2e", "a.b", "..\\x"])
def test_path_traversal_ids_rejected(client, env, bad):
    secret = os.path.join(os.path.dirname(env.E.HOME), "secret.json"); open(secret, "w").write("{}")
    for call in (lambda: client.get(f"/api/captures/{bad}"), lambda: client.get(f"/api/captures/{bad}/audio"),
                 lambda: client.delete(f"/api/captures/{bad}"), lambda: client.put(f"/api/captures/{bad}", json={"text": "x"})):
        assert call().status_code in (400, 404, 405)
    assert os.path.exists(secret)


def test_captures_module_refuses_traversal_ids(env):
    from voice_cloner import captures
    for bad in ("../secret", "a/b", "", None, "x" * 65, "a.b"):
        with pytest.raises(captures.CaptureError): captures.get(bad)


def test_silent_empty_and_garbage_audio_rejected(client):
    r = client.post("/api/transcribe", files={"file": ("s.wav", wav_bytes(1.0, amp=0.0))})
    assert r.status_code == 400 and "silent" in r.json()["detail"]
    r = client.post("/api/transcribe", files={"file": ("e.wav", b"")})
    assert r.status_code == 400 and r.json()["detail"]
    r = client.post("/api/transcribe", files={"file": ("e.wav", wav_bytes(0.01))})
    assert r.status_code == 400 and "empty" in r.json()["detail"]
    r = client.post("/api/transcribe", files={"file": ("g.webm", os.urandom(4000))})
    assert r.status_code == 400 and "Could not read" in r.json()["detail"]
    assert client.get("/api/captures").json()["items"] == []


def test_over_30_minutes_rejected(client, monkeypatch):
    from voice_cloner import captures
    monkeypatch.setattr(captures, "MAX_SECONDS", 2)           # same code path as 30 min, without a 30 min file
    r = client.post("/api/transcribe", files={"file": ("long.wav", wav_bytes(3.0, sr=8000))})
    assert r.status_code == 400 and "30 minutes" in r.json()["detail"]
    assert client.post("/api/transcribe", files={"file": ("ok.wav", wav_bytes(1.0))}).status_code == 200


def test_bad_form_values(client):
    f = {"file": ("a.wav", wav_bytes(1.0))}
    assert client.post("/api/transcribe", files=f, data={"language": "Klingon"}).status_code == 400
    assert client.post("/api/transcribe", files=f, data={"source": "radio"}).status_code == 400


def test_retranscribe_updates_capture(client, jobs, env, monkeypatch):
    cid = make_capture(client, jobs)["id"]
    monkeypatch.setattr(env.E, "transcribe_segments", lambda wav, sr, lang=None, **k: ([(0.0, 1.0, "fresh words", -0.1, 0.0)], lang))
    j = run_job(client, jobs, client.post(f"/api/captures/{cid}/retranscribe", json={"language": "English"}))
    assert j["status"] == "done" and j["result"]["text"] == "fresh words" and j["result"]["language"] == "English"
    cap = client.get(f"/api/captures/{cid}").json()
    assert cap["text"] == "fresh words" and cap["segments"] == [{"start": 0.0, "end": 1.0, "text": "fresh words"}]
    assert client.post("/api/captures/nope/retranscribe", json={"language": "Auto"}).status_code == 404
    assert client.post(f"/api/captures/{cid}/retranscribe", json={"language": "Klingon"}).status_code == 400


def test_promote_creates_voice_and_refuses_empty_transcript(client, jobs, env):
    cid = make_capture(client, jobs)["id"]
    j = run_job(client, jobs, client.post(f"/api/captures/{cid}/promote", json={"name": "My Voice!", "language": "English", "denoise": False, "consent": True}))
    assert j["status"] == "done", j
    assert "My_Voice" in j["result"]["voices"] and "My_Voice" in j["result"]["message"]
    d = f"{env.E.VOICES}/My_Voice"
    assert open(f"{d}/ref.txt", encoding="utf-8").read() == "hello there second part" and os.path.exists(f"{d}/ref.wav")
    client.put(f"/api/captures/{cid}", json={"text": "   "})
    r = client.post(f"/api/captures/{cid}/promote", json={"name": "other", "language": "English", "denoise": True, "consent": True})
    assert r.status_code == 400 and "Edit the text first" in r.json()["detail"]
    assert "other" not in env.E.list_voices()
    assert client.post("/api/captures/zzz/promote", json={"name": "o", "language": "English", "denoise": True, "consent": True}).status_code == 404
    assert client.post(f"/api/captures/{cid}/promote", json={"name": "!!!", "language": "English", "denoise": True, "consent": True}).status_code == 400


# ───────────── voice bundles ─────────────
def add_voice(env, name="alice", text="hi there", seconds=2.0, candidates=()):
    d = f"{env.E.VOICES}/{name}"; os.makedirs(d, exist_ok=True)
    open(f"{d}/ref.wav", "wb").write(wav_bytes(seconds)); open(f"{d}/ref.txt", "w", encoding="utf-8").write(text)
    open(f"{d}/prompt.pt", "wb").write(b"pickle-not-exported")
    for cid in candidates:
        os.makedirs(f"{d}/candidates", exist_ok=True)
        open(f"{d}/candidates/{cid}.wav", "wb").write(wav_bytes(1.0, freq=300)); open(f"{d}/candidates/{cid}.txt", "w").write("cand")
    return d


def sha(path): return hashlib.sha256(open(path, "rb").read()).hexdigest()


def make_zip(path, members, meta=None, raw_names=None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in members.items(): z.writestr(n, data)
        if meta is not None: z.writestr("voice.json", json.dumps(meta))
    return path


def snapshot(root):
    return sorted(os.path.join(dp, f) for dp, _, fs in os.walk(root) for f in fs)


def test_export_import_round_trip_keeps_hash(client, env):
    add_voice(env, "alice", "مرحبا hello", candidates=("cand-1",))
    r = client.get("/api/voices/alice/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert 'filename="voice-alice.zip"' in r.headers["content-disposition"] and r.headers["content-disposition"].startswith("attachment")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(z.namelist()) == ["candidates/cand-1.txt", "candidates/cand-1.wav", "ref.txt", "ref.wav", "voice.json"]   # no prompt.pt
    meta = json.loads(z.read("voice.json"))
    from voice_cloner import __version__
    assert meta["schema"] == 1 and meta["name"] == "alice" and meta["app_version"] == __version__ and meta["created"]
    assert meta["ref_sha256"] == hashlib.sha256(z.read("ref.wav")).hexdigest()
    before = sha(f"{env.E.VOICES}/alice/ref.wav")
    shutil.rmtree(f"{env.E.VOICES}/alice")
    imp = client.post("/api/voices/import", files={"file": ("voice-alice.zip", r.content)}, data={"overwrite": "false", "consent": "true"})
    assert imp.status_code == 200 and imp.json() == {"name": "alice", "voices": ["alice"]}
    assert sha(f"{env.E.VOICES}/alice/ref.wav") == before
    assert open(f"{env.E.VOICES}/alice/ref.txt", encoding="utf-8").read() == "مرحبا hello"
    assert os.path.exists(f"{env.E.VOICES}/alice/candidates/cand-1.wav")
    assert not [d for d in os.listdir(env.home) if d.startswith(".import-")]


def test_export_non_ascii_name_has_ascii_filename_and_unknown_is_404(client, env):
    add_voice(env, "علی")
    r = client.get("/api/voices/علی/export")
    assert r.status_code == 200
    r.headers["content-disposition"].encode("ascii")
    assert "filename*=UTF-8''" in r.headers["content-disposition"]
    assert client.get("/api/voices/ghost/export").status_code == 404
    assert client.get("/api/voices/..%2Fx/export").status_code in (400, 404)


def test_import_overwrite_semantics(client, env):
    add_voice(env, "bob", "first", seconds=1.0)
    blob = client.get("/api/voices/bob/export").content
    add_voice(env, "bob", "second", seconds=3.0)
    r = client.post("/api/voices/import", files={"file": ("v.zip", blob)}, data={"consent": "true"})
    assert r.status_code == 409 and "overwrite" in r.json()["detail"]
    assert open(f"{env.E.VOICES}/bob/ref.txt").read() == "second"
    r = client.post("/api/voices/import", files={"file": ("v.zip", blob)}, data={"overwrite": "true", "consent": "true"})
    assert r.status_code == 200 and r.json()["name"] == "bob"
    assert open(f"{env.E.VOICES}/bob/ref.txt").read() == "first" and not os.path.exists(f"{env.E.VOICES}/bob/prompt.pt")
    assert not [d for d in os.listdir(env.E.VOICES) if ".old-" in d]


def test_import_sanitises_voice_name(client, env, tmp_path):
    ref = wav_bytes(1.0)
    p = make_zip(str(tmp_path / "n.zip"), {"ref.wav": ref}, {"schema": 1, "name": "../../Evil Name!", "ref_sha256": hashlib.sha256(ref).hexdigest()})
    r = client.post("/api/voices/import", files={"file": ("n.zip", open(p, "rb").read())}, data={"consent": "true"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Evil_Name"
    assert os.listdir(env.E.VOICES) == ["Evil_Name"]


def _evil_cases(tmp_path):
    ref = wav_bytes(1.0); good = {"ref.wav": ref, "ref.txt": "x"}
    cases = {}
    cases["zip-slip"] = make_zip(str(tmp_path / "a.zip"), {**good, "../escape.txt": "pwn"})
    cases["nested-slip"] = make_zip(str(tmp_path / "a2.zip"), {**good, "candidates/../../escape.txt": "pwn"})
    cases["absolute"] = make_zip(str(tmp_path / "b.zip"), {**good, "/tmp/abs_escape.txt": "pwn"})
    cases["backslash"] = make_zip(str(tmp_path / "b2.zip"), {**good, "..\\escape.txt": "pwn"})
    cases["unknown-member"] = make_zip(str(tmp_path / "c.zip"), {**good, "prompt.pt": b"pickle"})
    p = str(tmp_path / "d.zip")
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("ref.wav", ref)
        info = zipfile.ZipInfo("ref.txt"); info.create_system = 3; info.external_attr = (0o120777 << 16)
        z.writestr(info, "/etc/passwd")
    cases["symlink"] = p
    cases["missing-ref"] = make_zip(str(tmp_path / "e.zip"), {"ref.txt": "x"}, {"schema": 1, "name": "v"})
    cases["bad-hash"] = make_zip(str(tmp_path / "f.zip"), good, {"schema": 1, "name": "v", "ref_sha256": "0" * 64})
    cases["bad-cand-hash"] = make_zip(str(tmp_path / "f2.zip"), {**good, "candidates/c1.wav": ref}, {"schema": 1, "name": "v", "candidates": {"c1": "1" * 64}})
    cases["not-audio"] = make_zip(str(tmp_path / "g.zip"), {"ref.wav": b"definitely not audio" * 20, "ref.txt": "x"}, {"schema": 1, "name": "v"})
    cases["silent-ref"] = make_zip(str(tmp_path / "g2.zip"), {"ref.wav": wav_bytes(1.0, amp=0), "ref.txt": "x"})
    cases["too-many"] = make_zip(str(tmp_path / "h.zip"), {**good, **{f"candidates/c{i}.txt": "x" for i in range(45)}})
    cases["bomb"] = make_zip(str(tmp_path / "i.zip"), {"ref.wav": ref, "ref.txt": "x", "candidates/big.txt": b"0" * (130 * 1024 * 1024)})
    cases["bomb-ratio"] = make_zip(str(tmp_path / "i2.zip"), {"ref.wav": ref, "candidates/big.wav": b"\0" * (30 * 1024 * 1024)})
    cases["bad-json"] = make_zip(str(tmp_path / "j.zip"), good)
    with zipfile.ZipFile(cases["bad-json"], "a") as z: z.writestr("voice.json", "{nope")
    cases["future-schema"] = make_zip(str(tmp_path / "k.zip"), good, {"schema": 99, "name": "v"})
    cases["not-a-zip"] = str(tmp_path / "l.zip"); open(cases["not-a-zip"], "wb").write(b"PK nope")
    cases["empty-zip"] = make_zip(str(tmp_path / "m.zip"), {})
    cases["bad-utf8-text"] = make_zip(str(tmp_path / "n.zip"), {"ref.wav": ref, "ref.txt": b"\xff\xfe\xfa"})
    return cases


def test_malicious_zips_rejected_without_writing_outside_voices(client, env, tmp_path):
    from voice_cloner import profiles
    work = tmp_path / "zips"; work.mkdir()
    cases = _evil_cases(work)
    sentinel = [str(tmp_path / "escape.txt"), str(tmp_path / "home" / "escape.txt"), "/tmp/abs_escape.txt", str(work / "escape.txt")]
    before_home = snapshot(env.home)
    for label, path in cases.items():
        with pytest.raises(profiles.ProfileError):
            profiles.import_voice_zip(path)
        r = client.post("/api/voices/import", files={"file": (f"{label}.zip", open(path, "rb").read())}, data={"consent": "true"})
        assert r.status_code == 400 and r.json()["detail"], label
        assert env.E.list_voices() == [], label
    assert snapshot(env.home) == before_home                       # nothing at all was left behind
    assert not [d for d in os.listdir(env.home) if d.startswith(".import-")]
    assert not any(os.path.exists(s) for s in sentinel)


def test_failed_overwrite_keeps_existing_voice(client, env, tmp_path):
    add_voice(env, "keeper", "orig")
    ref = wav_bytes(1.0)
    p = make_zip(str(tmp_path / "bad.zip"), {"ref.wav": ref}, {"schema": 1, "name": "keeper", "ref_sha256": "f" * 64})
    r = client.post("/api/voices/import", files={"file": ("bad.zip", open(p, "rb").read())}, data={"overwrite": "true", "consent": "true"})
    assert r.status_code == 400 and open(f"{env.E.VOICES}/keeper/ref.txt").read() == "orig"


# ───────────── bindings + speak ─────────────
def test_bindings_crud_and_validation(client, env):
    add_voice(env, "v1"); add_voice(env, "v2")
    assert client.get("/api/bindings").json() == {"bindings": {}}
    assert client.put("/api/bindings", json={"client": "claude-code", "voice": "v1"}).json() == {"bindings": {"claude-code": "v1"}}
    assert client.put("/api/bindings", json={"client": "claude-code", "voice": "v2"}).json()["bindings"] == {"claude-code": "v2"}
    assert json.load(open(f"{env.E.HOME}/bindings.json")) == {"claude-code": "v2"}
    assert not os.path.exists(f"{env.E.HOME}/bindings.json.tmp")
    for bad in ("", "a b", "x" * 61, "../x", "a/b"):
        assert client.put("/api/bindings", json={"client": bad, "voice": "v1"}).status_code == 400, bad
    assert client.put("/api/bindings", json={"client": "c", "voice": "ghost"}).status_code == 404
    assert client.delete("/api/bindings/claude-code").json() == {"bindings": {}}
    assert client.delete("/api/bindings/claude-code").status_code == 404
    assert client.delete("/api/bindings/a b").status_code == 400


def test_bindings_limit_100(client, env):
    add_voice(env, "v1")
    for i in range(100): assert client.put("/api/bindings", json={"client": f"c{i}", "voice": "v1"}).status_code == 200
    assert client.put("/api/bindings", json={"client": "one-too-many", "voice": "v1"}).status_code == 400
    assert client.put("/api/bindings", json={"client": "c5", "voice": "v1"}).status_code == 200   # updating is still fine


@pytest.fixture
def fake_generate(env, monkeypatch):
    calls = []

    def gen(voice, ref_audio, ref_text, text, language, adapter, quality, denoise, speed, pause_scale, model=None, fallback=True, progress=None):
        calls.append({"voice": voice, "text": text, "language": language, "quality": quality, "speed": speed})
        if progress: progress(0.5, desc="x")
        stamp = "20260101-000000"
        open(f"{env.E.HISTORY}/{stamp}.wav", "wb").write(wav_bytes(1.0)); open(f"{env.E.HISTORY}/{stamp}.srt", "w").write("1\n")
        env.E.S.clear()
        env.E.S.update(chunks=[{"text": text, "spoken": text, "sim": 0.9, "err": 0.0, "model": "m", "heard": text}], spans=[(0.0, 1.0)])
        return f"{env.E.HISTORY}/{stamp}.wav", [], "", ["1"]
    monkeypatch.setattr(env.E, "studio_generate", gen)
    return calls


def speak(cl, jobs, **body):
    r = cl.post("/api/speak", json={"text": "Hello world", **body})
    return r if r.status_code != 200 else run_job(cl, jobs, r)


def test_speak_voice_resolution_order(client, jobs, env, fake_generate):
    r = client.post("/api/speak", json={"text": "hi"})
    assert r.status_code == 409 and "No voices" in r.json()["detail"]
    add_voice(env, "alpha"); add_voice(env, "zeta"); add_voice(env, "mid")
    j = speak(client, jobs)                                                   # no voice, no client → first voice
    assert j["result"]["bound_voice"] == "alpha" and fake_generate[-1]["voice"] == "alpha"
    client.put("/api/bindings", json={"client": "codex", "voice": "zeta"})
    assert speak(client, jobs, client="codex")["result"]["bound_voice"] == "zeta"        # binding for client
    assert speak(client, jobs, client="unbound")["result"]["bound_voice"] == "alpha"     # unknown client → first
    assert speak(client, jobs, client="codex", voice="mid")["result"]["bound_voice"] == "mid"   # explicit wins
    shutil.rmtree(f"{env.E.VOICES}/zeta")
    assert speak(client, jobs, client="codex")["result"]["bound_voice"] == "alpha"       # stale binding is skipped
    assert client.post("/api/speak", json={"text": "hi", "voice": "ghost"}).status_code == 404
    assert client.post("/api/speak", json={"text": "hi", "voice": "../x"}).status_code == 400
    assert client.post("/api/speak", json={"text": "hi", "quality": "Turbo"}).status_code == 400
    assert client.post("/api/speak", json={"text": ""}).status_code == 422


def test_speak_result_shape_and_engine_call(client, jobs, env, fake_generate):
    add_voice(env, "alpha")
    j = speak(client, jobs, text="Salaam", language="English", quality="Draft", speed=1.1, format="wav")
    assert j["status"] == "done" and any(e["type"] == "progress" for e in j["job"].events)
    res = j["result"]
    assert res["stamp"] == "20260101-000000" and res["bound_voice"] == "alpha"
    assert res["files"] == {"wav": "/api/history/20260101-000000/wav", "srt": "/api/history/20260101-000000/srt"}
    assert res["audio"] == res["files"]["wav"]
    assert res["parts"] == [{"index": 1, "text": "Salaam", "spoken": "Salaam", "sim": 0.9, "err": 0.0, "badge": env.E.badge(0.9, 0.0),
                             "model": "m", "heard": "Salaam", "start": 0.0, "end": 1.0}]
    assert fake_generate[-1] == {"voice": "alpha", "text": "Salaam", "language": "English", "quality": fake_generate[-1]["quality"], "speed": 1.1}
    assert fake_generate[-1]["quality"].startswith("Draft")
