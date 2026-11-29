"""HTTP API: every route exercised through FastAPI's TestClient with the fake model from conftest."""
import base64, json, os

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
    r = client.post("/api/voices", data={"name": name, "language": "Urdu", "ref_text": "میرا نام علی ہے۔"}, files={"file": ("ref.wav", WAV, "audio/wav")})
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
    r = client.post("/api/datasets/prepare", data={"name": "apids", "language": "Urdu", "min_len": "0.5", "max_len": "1.2"}, files=[("files", ("a.wav", WAV, "audio/wav"))])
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
