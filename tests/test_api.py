"""HTTP API: every route exercised through FastAPI's TestClient with the fake model from conftest."""
import base64, json, os, time

import pytest

pytest.importorskip("fastapi"); pytest.importorskip("httpx"); pytest.importorskip("multipart")
from fastapi.testclient import TestClient

WAV = b"RIFF....WAVE"   # the test stubs ignore the bytes: any unknown path loads as a tone


@pytest.fixture(scope="module")
def client(engine):
    from voice_cloner import api
    return TestClient(api.create_app())


def events(client, resp):
    assert resp.status_code == 200, resp.text
    out = []
    with client.stream("GET", f"/api/jobs/{resp.json()['job_id']}/events") as r:
        for line in r.iter_lines():
            if line.startswith("data: "): out.append(json.loads(line[6:]))
    return out


def final(evts):
    assert evts[-1]["type"] in ("done", "error"), evts[-1]
    return evts[-1]


@pytest.fixture(scope="module")
def voice(client, ref_clip):
    name = "apitest"
    r = client.post("/api/voices", data={"name": name, "language": "Urdu", "ref_text": "میرا نام علی ہے۔", "consent": "true"}, files={"file": ("ref.wav", WAV, "audio/wav")})
    done = final(events(client, r))
    assert done["type"] == "done", done
    return name


def test_status_lists_models_and_settings(client):
    s = client.get("/api/status").json()
    assert s["auto"].startswith("Auto") and any(m["id"] == "k2-fsa/OmniVoice" for m in s["models"])
    assert "Final — best quality" in s["quality"] and "Natural" in s["styles"] and s["languages"] == ["Urdu", "English"]


def test_voice_created_listed_and_audio_served(client, voice):
    assert voice in client.get("/api/voices").json()["voices"]
    d = client.get(f"/api/voices/{voice}").json()
    assert d["text"].startswith("میرا") and d["quality"]
    assert client.get(d["audio"]).headers["content-type"] == "audio/wav"


def test_generate_streams_progress_then_parts_and_files(client, voice):
    r = client.post("/api/generate", json={"voice": voice, "text": "پہلا جملہ۔\n\nدوسرا جملہ۔", "quality": "Final", "model": "Auto — best model, with fallbacks"})
    evts = events(client, r)
    assert any(e["type"] == "progress" for e in evts)
    res = final(evts)["result"]
    assert len(res["parts"]) == 2 and res["parts"][0]["badge"] and set(res["files"]) >= {"wav", "srt"}
    assert client.get(res["files"]["wav"]).status_code == 200
    assert client.get("/api/session").json()["parts"][1]["index"] == 2
    assert client.get("/api/session/parts/1/audio").headers["content-type"] == "audio/wav"


def test_retake_replaces_one_part(client, voice):
    events(client, client.post("/api/generate", json={"voice": voice, "text": "ایک۔\n\nدو۔", "quality": "Draft"}))
    res = final(events(client, client.post("/api/retake", json={"index": 2, "text": "نیا جملہ۔"})))["result"]
    assert res["parts"][1]["text"] == "نیا جملہ۔"


def test_retake_before_generate_and_bad_index(client, voice):
    events(client, client.post("/api/generate", json={"voice": voice, "text": "ایک۔", "quality": "Draft"}))
    assert client.post("/api/retake", json={"index": 9, "text": ""}).status_code == 400


def test_generate_error_reaches_browser(client, voice):
    # whitespace passes length validation but the engine rejects it → job ends with an error event
    done = final(events(client, client.post("/api/generate", json={"voice": voice, "text": "   ", "quality": "Draft"})))
    assert done["type"] == "error" and "script" in done["message"]


def test_validation_rejects_bad_input(client, voice):
    assert client.post("/api/generate", json={"voice": voice, "text": "x", "quality": "Nope"}).status_code == 400
    assert client.post("/api/generate", json={"voice": "../etc", "text": "x"}).status_code == 400
    assert client.post("/api/generate", json={"voice": voice, "text": "x", "speed": 9}).status_code == 422
    assert client.post("/api/generate", json={"voice": voice, "text": "x", "language": "French"}).status_code == 422


def test_live_streams_pcm_audio(client, voice):
    evts = events(client, client.post("/api/live", json={"voice": voice, "text": "یہ ایک جملہ ہے۔ یہ دوسرا ہے۔", "fast": True}))
    audio = [e for e in evts if e["type"] == "audio"]
    assert audio and audio[0]["sr"] == 24000 and len(base64.b64decode(audio[0]["pcm"])) > 0
    assert final(evts)["type"] == "done"


def test_batch_returns_a_zip(client, voice):
    done = final(events(client, client.post("/api/batch", json={"voice": voice, "scripts": "پہلا۔\n---\nدوسرا۔", "quality": "Draft"})))["result"]
    r = client.get(done["zip"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"


def test_history_listing_and_file_safety(client, voice):
    events(client, client.post("/api/generate", json={"voice": voice, "text": "تاریخ۔", "quality": "Draft"}))
    items = client.get("/api/history").json()["items"]
    assert items and items[0]["files"]["wav"].startswith("/api/history/")
    assert client.get("/api/history/..%2Fsecret/wav").status_code in (400, 404)
    assert client.get("/api/history/abc/exe").status_code == 404
    assert client.get("/api/downloads/..%2Fvoices").status_code == 404


def test_voice_name_traversal_blocked(client):
    assert client.get("/api/voices/..%2F..%2Fetc").status_code in (400, 404)
    assert client.get("/api/voices/nope").status_code == 404


def test_pronunciation_roundtrip_and_preview(client):
    assert client.put("/api/pronunciation", json={"rules": "Claude = کلاڈ"}).status_code == 200
    assert "Claude" in client.get("/api/pronunciation").json()["rules"]
    assert client.get("/api/pronunciation/preview", params={"text": "Claude کہتا ہے", "language": "Urdu"}).json()["spoken"]


def test_dataset_prepare_edit_and_clips(client, engine):
    def fake_transcribe(wav, sr, lang=None, task="transcribe", vad=True):
        return [(i * 1.3, i * 1.3 + 1.0, f"کلپ {i}", -0.2, 0.0) for i in range(6)], "ur"
    saved = (engine.transcribe_segments, engine.M["asr"], engine.M["asr_failed"])
    engine.transcribe_segments, engine.M["asr"], engine.M["asr_failed"] = fake_transcribe, object(), False
    try: _dataset_flow(client)
    finally: engine.transcribe_segments, engine.M["asr"], engine.M["asr_failed"] = saved


def _dataset_flow(client):
    r = client.post("/api/datasets/prepare", data={"name": "apids", "language": "Urdu", "min_len": "0.5", "max_len": "1.2", "consent": "true"}, files=[("files", ("a.wav", WAV, "audio/wav"))])
    done = final(events(client, r))
    assert done["type"] == "done", done
    clips = client.get("/api/datasets/apids/clips").json()["clips"]
    assert len(clips) >= 5
    fixed = client.put("/api/datasets/apids/clips", json=[{"id": clips[0]["id"], "text": "درست متن"}])
    assert fixed.status_code == 200 and client.get("/api/datasets/apids/clips").json()["clips"][0]["text"] == "درست متن"
    assert client.put("/api/datasets/missing/clips", json=[]).status_code == 400


def test_train_requires_prepared_dataset(client):
    assert client.post("/api/train", json={"name": "ghost"}).status_code == 400
    assert client.post("/api/train", json={"name": "x", "steps": 1}).status_code == 422
    assert "Nothing" in client.post("/api/train/stop").json()["message"] or "Stopping" in client.post("/api/train/stop").json()["message"]


def test_unknown_job_is_404_and_cors_is_local_only(client):
    assert client.get("/api/jobs/nope/events").status_code == 404
    ok = client.options("/api/status", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options("/api/status", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


# ═════════ hardening: sessions, auth, limits, persistence, cancel, metrics ═════════
def test_two_sessions_do_not_share_retake_state(client, voice):
    a, b = {"X-Session": "tab-a"}, {"X-Session": "tab-b"}
    events(client, client.post("/api/generate", json={"voice": voice, "text": "ایک۔\n\nدو۔", "quality": "Draft"}, headers=a))
    assert len(client.get("/api/session", headers=a).json()["parts"]) == 2
    assert client.get("/api/session", headers=b).json()["parts"] == []                      # b never rendered anything
    assert client.post("/api/retake", json={"index": 1, "text": ""}, headers=b).status_code == 409
    events(client, client.post("/api/generate", json={"voice": voice, "text": "صرف ایک۔", "quality": "Draft"}, headers=b))
    assert len(client.get("/api/session", headers=a).json()["parts"]) == 2                  # a unchanged by b's render
    assert client.get("/api/session/parts/1/audio", params={"session": "tab-a"}).status_code == 200
    assert client.get("/api/session/parts/2/audio", params={"session": "tab-b"}).status_code == 404


def test_health_is_open_and_api_key_protects_everything_else(engine, monkeypatch):
    from voice_cloner import api
    monkeypatch.setenv("VOICE_CLONER_API_KEY", "s3cret")
    c = TestClient(api.create_app())
    assert c.get("/api/health").json()["auth_required"] is True
    assert c.get("/api/status").status_code == 401
    assert c.get("/api/status", headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.get("/api/status", headers={"X-API-Key": "s3cret"}).status_code == 200
    assert c.get("/api/history", params={"key": "s3cret"}).status_code == 200              # audio/SSE tags cannot set headers
    bad = c.options("/api/status", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    assert bad.status_code == 200                                                          # preflight is never blocked


def test_unauthorised_error_is_readable_by_the_browser(engine, monkeypatch):
    from voice_cloner import api
    monkeypatch.setenv("VOICE_CLONER_API_KEY", "k")
    r = TestClient(api.create_app()).get("/api/status", headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 401 and r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_upload_limit_and_rate_limit(engine, monkeypatch):
    from voice_cloner import api
    monkeypatch.setenv("VOICE_CLONER_MAX_UPLOAD_MB", "0.001"); monkeypatch.setenv("VOICE_CLONER_RATE", "3")
    c = TestClient(api.create_app())
    big = c.post("/api/reference/analyze", files={"file": ("a.wav", b"x" * 5000, "audio/wav")})
    assert big.status_code == 413
    codes = [c.post("/api/train/stop").status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and 429 in codes[3:]


def test_finished_job_survives_memory_loss(client, voice):
    from voice_cloner import api
    r = client.post("/api/generate", json={"voice": voice, "text": "محفوظ۔", "quality": "Draft"})
    jid = r.json()["job_id"]; res = final(events(client, r))["result"]
    api.JOBS.pop(jid)                                                                      # as after an API restart
    st = client.get(f"/api/jobs/{jid}").json()
    assert st["status"] == "done" and st["result"]["stamp"] == res["stamp"]
    replay = []
    with client.stream("GET", f"/api/jobs/{jid}/events") as s:
        replay = [json.loads(l[6:]) for l in s.iter_lines() if l.startswith("data: ")]
    assert replay[-1]["type"] == "done" and replay[-1]["result"]["stamp"] == res["stamp"]
    assert client.get("/api/jobs/does-not-exist").status_code == 404


def test_cancel_queued_job_never_runs_and_running_job_stops(client, voice):
    import threading
    from voice_cloner import api
    gate, started = threading.Event(), threading.Event()
    def blocker(job): started.set(); gate.wait(10); return {"ok": True}
    api.submit("blocker", blocker); assert started.wait(5)
    queued = client.post("/api/generate", json={"voice": voice, "text": "قطار۔", "quality": "Draft"}).json()["job_id"]
    assert client.get(f"/api/jobs/{queued}").json()["position"] >= 1
    assert client.post(f"/api/jobs/{queued}/cancel").json()["status"] == "cancelled"
    gate.set()
    evts = events(client, type("R", (), {"status_code": 200, "json": lambda self: {"job_id": queued}, "text": ""})())
    assert evts[-1] == {"type": "error", "message": "Cancelled"}
    # a running job stops at its next progress step
    ran = threading.Event()
    def slow(job):
        ran.set()
        for _ in range(200):
            job.check(); time.sleep(0.02)
        return {"ok": True}
    j = api.submit("slow", slow); assert ran.wait(5)
    client.post(f"/api/jobs/{j.id}/cancel")
    deadline = time.time() + 5
    while j.status not in api.FINAL and time.time() < deadline: time.sleep(0.02)
    assert j.status == "cancelled"


def test_metrics_aggregate_jobs_badges_and_models(client, voice):
    events(client, client.post("/api/generate", json={"voice": voice, "text": "پیمائش۔", "quality": "Draft"}))
    m = client.get("/api/metrics").json()
    assert m["jobs"] >= 1 and m["by_kind"]["generate"]["jobs"] >= 1 and m["by_kind"]["generate"]["avg_seconds"] >= 0
    assert sum(m["badges"].values()) >= 1 and any("OmniVoice" in k for k in m["models"])


def test_eval_and_candidates_over_http(client, engine, voice, ref_clip, monkeypatch):
    def judge(wav, spoken, lang, ref_emb):
        engine.HEARD[id(wav)] = (wav, spoken)
        return engine.take_score(0.9, 0.02), 0.9, 0.02
    monkeypatch.setattr(engine, "judge", judge)
    done = final(events(client, client.post("/api/eval", json={"voice": voice, "label": "http", "limit": 2})))
    assert done["type"] == "done" and done["result"]["summary"]["sentences"] == 2
    run_id = done["result"]["id"]
    assert run_id in [r["id"] for r in client.get("/api/eval").json()["runs"]]
    assert client.get(f"/api/eval/{run_id}").json()["rows"][0]["heard"]
    assert client.get("/api/eval/nope").status_code == 404
    assert client.post("/api/eval/compare", json={"a": run_id, "b": run_id}).json()["verdict"] == "no clear difference"
    assert client.post("/api/eval", json={"voice": "../x"}).status_code == 400
    # candidates
    r = client.post(f"/api/voices/{voice}/candidates", data={"language": "Urdu", "text": "کلپ۔", "consent": "true"}, files={"file": ("c.wav", WAV, "audio/wav")})
    cid = final(events(client, r))["result"]["id"]
    assert client.get(f"/api/voices/{voice}/candidates").json()["candidates"] == [cid]
    ranked = final(events(client, client.post(f"/api/voices/{voice}/candidates/score", json={"n_sentences": 2})))["result"]
    assert ranked["judged"] and {x["id"] for x in ranked["ranking"]} == {"current", cid}
    assert "now the reference" in client.post(f"/api/voices/{voice}/candidates/{cid}/apply").json()["message"]
    assert client.post(f"/api/voices/{voice}/candidates/zzz/apply").status_code == 400


def test_parts_carry_time_spans_for_the_waveform(client, voice):
    done = final(events(client, client.post("/api/generate", json={"voice": voice, "text": "پہلا جملہ۔\n\nدوسرا جملہ۔", "quality": "Draft"})))
    parts = done["result"]["parts"]
    assert len(parts) == 2 and all(p["start"] is not None and p["end"] > p["start"] for p in parts)
    assert parts[1]["start"] >= parts[0]["end"]                       # parts do not overlap; the pause sits between them
