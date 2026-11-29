"""The v2 modules (assistant, export + effects, captures, profiles, speak, tool manifest) wired into the real app and driven over HTTP,
the way the browser and the MCP server drive them. Each module has its own unit tests; this checks the seams."""
import io, json, zipfile

import pytest

pytest.importorskip("fastapi"); pytest.importorskip("httpx"); pytest.importorskip("multipart")
from fastapi.testclient import TestClient

from test_api import WAV, events, final


@pytest.fixture(scope="module")
def client(engine):
    from voice_cloner import api
    return TestClient(api.create_app())


@pytest.fixture(scope="module")
def voice(client, ref_clip):
    r = client.post("/api/voices", data={"name": "v2voice", "language": "Urdu", "ref_text": "میرا نام علی ہے۔", "consent": "true"}, files={"file": ("ref.wav", WAV, "audio/wav")})
    assert final(events(client, r))["type"] == "done"
    return "v2voice"


@pytest.fixture(scope="module")
def stamp(client, voice):
    r = client.post("/api/generate", json={"voice": voice, "language": "Urdu", "text": "پہلا جملہ۔ دوسرا جملہ۔", "quality": "Draft"})
    done = final(events(client, r))
    assert done["type"] == "done", done
    return done["result"]["stamp"]


def test_export_route_is_not_shadowed_by_the_history_file_route(client, stamp):
    """/api/history/{stamp}/{ext} exists too; /export and /bundle must win over it."""
    assert client.get(f"/api/history/{stamp}/export?format=wav").status_code == 200
    assert client.get(f"/api/history/{stamp}/wav").status_code == 200


def test_history_json_keeps_sentence_spans(engine, stamp):
    meta = json.load(open(f"{engine.HISTORY}/{stamp}.json", encoding="utf-8"))
    assert meta["spans"] and all(0 <= a < b for a, b in meta["spans"])


@pytest.mark.parametrize("fmt", ["wav", "mp3", "flac", "ogg", "opus", "m4a"])
def test_every_export_format_downloads(client, stamp, fmt):
    import shutil
    if fmt != "wav" and not shutil.which("ffmpeg"): pytest.skip("ffmpeg not installed")
    r = client.get(f"/api/history/{stamp}/export?format={fmt}&sample_rate=44100&normalize=true")
    assert r.status_code == 200 and len(r.content) > 500, r.text[:200]


def test_bundle_has_mix_subtitles_and_stems(client, stamp):
    import shutil
    if not shutil.which("ffmpeg"): pytest.skip("ffmpeg not installed")
    r = client.get(f"/api/history/{stamp}/bundle?formats=wav,mp3&stems=true&srt=true")
    assert r.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert f"{stamp}.wav" in names and f"{stamp}.srt" in names and "info.json" in names and any(n.startswith("stems/") for n in names)


def test_effects_apply_makes_a_new_version_and_keeps_the_original(client, engine, stamp):
    import hashlib
    before = hashlib.sha256(open(f"{engine.HISTORY}/{stamp}.wav", "rb").read()).hexdigest()
    r = client.post("/api/effects/apply", json={"stamp": stamp, "preset": "Radio"})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["stamp"] != stamp and new["parent"] == stamp
    assert hashlib.sha256(open(f"{engine.HISTORY}/{stamp}.wav", "rb").read()).hexdigest() == before
    assert new["stamp"] in [h["stamp"] for h in client.get("/api/history").json()["items"]]


def test_unknown_stamp_and_bad_format_are_plain_errors(client, stamp):
    assert client.get("/api/history/nope-123/export?format=wav").status_code == 404
    assert client.get(f"/api/history/{stamp}/export?format=exe").status_code == 400
    assert client.get("/api/history/..%2Fx/export?format=wav").status_code in (400, 404)


def test_capture_lifecycle_and_promote_to_voice(client, monkeypatch, engine, ref_clip):
    monkeypatch.setattr(engine, "transcribe_segments", lambda wav, sr, lang=None, task="transcribe", vad=True:
                        ([(0.0, 1.0, "یہ ایک آزمائش ہے", -0.1, 0.0)], lang or "ur"))
    r = client.post("/api/transcribe", data={"language": "Urdu", "save": "true", "source": "upload"}, files={"file": ("c.wav", WAV, "audio/wav")})
    if r.status_code == 400:                      # the stub clip is not real audio: build a real WAV instead
        import math, struct, wave
        b = io.BytesIO(); w = wave.open(b, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 220 * i / 24000))) for i in range(24000 * 3))); w.close()
        r = client.post("/api/transcribe", data={"language": "Urdu", "save": "true", "source": "upload"}, files={"file": ("c.wav", b.getvalue(), "audio/wav")})
    done = final(events(client, r)); assert done["type"] == "done", done
    cid = done["result"]["id"]
    assert cid in [c["id"] for c in client.get("/api/captures").json()["items"]]
    assert client.put(f"/api/captures/{cid}", json={"title": "my clip", "favorite": True}).status_code == 200
    r = client.post(f"/api/captures/{cid}/promote", json={"name": "from-capture", "language": "Urdu", "denoise": False, "consent": True})
    assert final(events(client, r))["type"] == "done"
    assert "from-capture" in client.get("/api/voices").json()["voices"]
    assert client.delete(f"/api/captures/{cid}").status_code == 200
    assert client.get(f"/api/captures/{cid}").status_code == 404


def test_voice_profile_round_trip(client, voice):
    z = client.get(f"/api/voices/{voice}/export")
    assert z.status_code == 200 and zipfile.ZipFile(io.BytesIO(z.content)).testzip() is None
    r = client.post("/api/voices/import", data={"overwrite": "true", "consent": "true"}, files={"file": ("v.zip", z.content, "application/zip")})
    assert r.status_code == 200 and r.json()["name"]
    assert client.post("/api/voices/import", data={"overwrite": "false", "consent": "true"}, files={"file": ("v.zip", z.content, "application/zip")}).status_code in (400, 409)


def test_speak_uses_the_binding_for_the_client(client, voice):
    assert client.put("/api/bindings", json={"client": "claude-code", "voice": voice}).status_code == 200
    r = client.post("/api/speak", json={"text": "آزمائشی", "client": "claude-code", "quality": "Draft"})
    done = final(events(client, r)); assert done["type"] == "done", done
    assert done["result"]["bound_voice"] == voice
    assert client.get("/api/bindings").json()["bindings"]["claude-code"] == voice
    assert client.delete("/api/bindings/claude-code").status_code == 200


def test_assistant_answers_from_the_docs_without_an_llm(client, monkeypatch):
    monkeypatch.setenv("VOICE_CLONER_LLM", "none")
    r = client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "How do I clone my voice?"}], "stream": False})
    assert r.status_code == 200
    j = r.json()
    assert j["mode"] == "extractive" and j["sources"] and "clon" in j["answer"].lower()


def test_tool_manifest_matches_the_mcp_tools(client):
    from voice_cloner import toolspec
    names = [t["name"] for t in client.get("/api/tools").json()["tools"]]
    assert names == [t["name"] for t in toolspec.TOOLS] and {"speak", "clone_voice", "ask_docs", "export_audio"} <= set(names)


def test_models_can_be_unloaded(client):
    done = final(events(client, client.post("/api/models/unload")))
    assert done["type"] == "done" and "unloaded" in done["result"]["message"]


def test_new_routes_respect_the_api_key(engine, monkeypatch, stamp):
    from voice_cloner import api
    monkeypatch.setenv("VOICE_CLONER_API_KEY", "s3cret")
    locked = TestClient(api.create_app())
    for path in (f"/api/history/{stamp}/export?format=wav", "/api/captures", "/api/assistant/status", "/api/tools", "/api/export/formats"):
        assert locked.get(path).status_code == 401, path
        assert locked.get(path, headers={"x-api-key": "s3cret"}).status_code in (200, 404), path


def test_answers_and_sources_do_not_leak_retrieval_keyword_lines(client, monkeypatch):
    monkeypatch.setenv("VOICE_CLONER_LLM", "none")
    j = client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "training kab rokni chahiye?"}], "stream": False}).json()
    assert "search keywords" not in j["answer"].lower()
    assert all("search keywords" not in s["text"].lower() for s in j["sources"])
    assert len({s["heading"] for s in j["sources"]}) > 1          # the chips can tell the passages apart


def test_rebinding_host_and_cross_origin_writes_are_refused(client):
    assert client.get("/api/health", headers={"host": "evil.example.com"}).status_code == 200          # health stays open
    assert client.get("/api/voices", headers={"host": "evil.example.com"}).status_code == 403
    assert client.get("/api/voices", headers={"host": "192.168.1.5:8000"}).status_code != 403          # LAN IP literals are fine
    r = client.post("/api/models/unload", headers={"origin": "https://evil.example.com"})
    assert r.status_code == 403
    r = client.post("/api/models/unload", headers={"origin": "http://localhost:3000"})
    assert r.status_code != 403


def test_upload_is_capped_while_streaming_and_bad_length_is_400(client, monkeypatch):
    monkeypatch.setenv("VOICE_CLONER_MAX_UPLOAD_MB", "0.001")
    big = b"RIFF" + b"0" * 5000
    r = client.post("/api/transcribe", files={"file": ("a.wav", big, "audio/wav")})
    assert r.status_code == 413
    assert client.post("/api/models/unload", headers={"content-length": "abc"}).status_code in (400, 422)


def test_cgnat_and_unc_are_blocked():
    from voice_cloner import toolspec
    import pytest
    with pytest.raises(toolspec.ToolError): toolspec._check_ip("100.64.1.2", "x")
    with pytest.raises(toolspec.ToolError): toolspec._local_audio("\\\\host\\share\\x.wav")
