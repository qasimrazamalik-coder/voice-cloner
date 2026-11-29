"""Multi-voice renders (POST /api/multi), advanced generation overrides, and hosted-studio CORS / Private Network Access."""
import io, json, os, shutil, threading, time, wave, zipfile

import numpy as np
import pytest

pytest.importorskip("fastapi"); pytest.importorskip("httpx"); pytest.importorskip("multipart")
from fastapi.testclient import TestClient

WAV = b"RIFF....WAVE"
HOSTED = "https://voice-cloner-ten.vercel.app"


@pytest.fixture(scope="module")
def client(engine):
    from voice_cloner import api
    return TestClient(api.create_app())


def events(client, resp):
    assert resp.status_code == 200, resp.text
    with client.stream("GET", f"/api/jobs/{resp.json()['job_id']}/events") as r:
        return [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]


def result(client, resp):
    evts = events(client, resp)
    assert evts[-1]["type"] == "done", evts[-1]
    return evts[-1]["result"], evts


def read_wav(content):
    with wave.open(io.BytesIO(content)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32767, w.getframerate()


@pytest.fixture(scope="module")
def voices(client, ref_clip):
    names = ["multi-a", "multi-b", "multi-c"]
    for n in names:
        r = client.post("/api/voices", data={"name": n, "language": "Urdu", "ref_text": "میرا نام علی ہے۔", "consent": "true"}, files={"file": ("ref.wav", WAV, "audio/wav")})
        assert events(client, r)[-1]["type"] == "done"
    return names


# ═════════ simultaneous ═════════
def test_simultaneous_result_shape_and_files(client, voices):
    body = {"mode": "simultaneous", "voices": voices[:2], "text": "پہلا جملہ ہے۔ دوسرا جملہ ذرا لمبا ہے۔", "quality": "Draft"}
    res, evts = result(client, client.post("/api/multi", json=body))
    assert any(e["type"] == "progress" for e in evts)
    assert res["mode"] == "simultaneous" and res["stamp"].startswith("multi-") and res["mix"] is None
    assert [t["voice"] for t in res["takes"]] == voices[:2]
    for t in res["takes"]:
        assert set(t) == {"voice", "files", "sim", "err", "badge", "duration"} and t["badge"] and t["duration"] > 0
        assert t["files"]["wav"].startswith(f"/api/multi/{res['stamp']}/")
        r = client.get(t["files"]["wav"]); assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
        if "mp3" in t["files"]: assert client.get(t["files"]["mp3"]).status_code == 200
    z = client.get(res["zip"])
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert any(n.endswith("multi-a.wav") for n in names) and any(n.endswith("multi-b.wav") for n in names)
    assert res["stamp"] not in [i["stamp"] for i in client.get("/api/history").json()["items"]]   # no mix → nothing for history


def test_simultaneous_mix_is_longest_take_and_does_not_clip(client, voices, engine, monkeypatch):
    # Make voice "multi-c" come out longer and loud, so the overlay length and the clip guard are both tested.
    real = engine.gen_takes
    def gen(spoken, voice, lang, steps, speed, n):
        w = real(spoken, voice, lang, steps, speed, n)
        return [np.clip(x * 3.0, -0.97, 0.97) for x in w]
    monkeypatch.setattr(engine, "gen_takes", gen)
    body = {"mode": "simultaneous", "voices": voices, "text": "ایک جملہ۔\n\nدوسرا۔", "quality": "Draft", "mix": True, "pause_scale": 1.0}
    res, _ = result(client, client.post("/api/multi", json=body))
    takes = [read_wav(client.get(t["files"]["wav"]).content)[0] for t in res["takes"]]
    mix, sr = read_wav(client.get(res["mix"]["wav"]).content)
    assert sr == 24000 and len(mix) == max(len(t) for t in takes)
    assert np.max(np.abs(mix)) <= 0.981                                # three loud voices summed, still under the 0.98 cap
    assert res["stamp"] in [i["stamp"] for i in client.get("/api/history").json()["items"]]   # the mix goes to history


def test_mix_tracks_pads_and_caps(engine):
    a, b = np.full(100, 0.9, np.float32), np.full(240, 0.9, np.float32)
    m = engine.mix_tracks([a, b, a], 24000)
    assert len(m) == 240 and np.max(np.abs(m)) <= 0.98 + 1e-6 and m[200] > 0


# ═════════ consecutive ═════════
def test_consecutive_order_gap_srt_and_txt(client, voices):
    lines = [{"voice": voices[0], "text": "السلام علیکم، آپ کیسے ہیں؟"}, {"voice": voices[1], "text": "میں ٹھیک ہوں، شکریہ۔"},
             {"voice": voices[0], "text": "Good to hear."}]
    res, _ = result(client, client.post("/api/multi", json={"mode": "consecutive", "lines": lines, "gap": 0.7, "quality": "Draft"}))
    assert res["mode"] == "consecutive" and [l["index"] for l in res["lines"]] == [1, 2, 3]
    assert [l["voice"] for l in res["lines"]] == [voices[0], voices[1], voices[0]] and res["lines"][1]["text"] == lines[1]["text"]
    for a, b in zip(res["lines"], res["lines"][1:]):
        assert b["start"] > a["end"] and abs((b["start"] - a["end"]) - 0.7) < 0.002
    assert set(res["files"]) >= {"wav", "srt", "txt"}
    audio, _ = read_wav(client.get(res["files"]["wav"]).content)
    assert abs(len(audio) / 24000 - res["lines"][-1]["end"]) < 0.01
    srt = client.get(res["files"]["srt"]).text
    cues = [blk.split("\n")[2] for blk in srt.strip().split("\n\n")]
    assert cues[0].startswith(f"[{voices[0]}] ") and all(c.startswith("[multi-") for c in cues)
    assert any(c.startswith(f"[{voices[1]}] ") for c in cues)
    txt = client.get(res["files"]["txt"]).text.strip().splitlines()
    assert txt == [f"{l['voice']}: {l['text']}" for l in lines]
    for l in res["lines"]:
        clip, _ = read_wav(client.get(l["file"]).content)
        assert abs(len(clip) / 24000 - (l["end"] - l["start"])) < 0.01 and set(l) >= {"sim", "err", "badge"}
    assert client.get(res["zip"]).status_code == 200
    hist = {i["stamp"]: i for i in client.get("/api/history").json()["items"]}
    assert res["stamp"] in hist and len(hist[res["stamp"]]["sentences"]) == 3 and "srt" in hist[res["stamp"]]["files"]


def test_multi_file_route_is_safe(client):
    assert client.get("/api/multi/..%2F..%2Fvoices/ref.wav").status_code in (400, 404)
    assert client.get("/api/multi/multi-x/../../ref.wav").status_code in (400, 404)
    assert client.get("/api/multi/multi-x/evil.exe").status_code == 404
    assert client.get("/api/multi/multi-nope/dialogue.wav").status_code == 404


# ═════════ validation ═════════
@pytest.mark.parametrize("body, code, needle", [
    ({"mode": "simultaneous", "voices": ["multi-a"], "text": "x"}, 422, ""),
    ({"mode": "simultaneous", "voices": ["multi-a", "multi-a"], "text": "x"}, 422, "repeat"),
    ({"mode": "simultaneous", "voices": ["multi-a", "multi-b"]}, 422, "needs 'text'"),
    ({"mode": "simultaneous", "voices": ["multi-a", "multi-b"], "text": "x" * 5001}, 422, ""),
    ({"mode": "simultaneous", "text": "x"}, 422, "needs 'voices'"),
    ({"mode": "simultaneous", "voices": ["multi-a", "ghost"], "text": "x"}, 400, "Unknown voice"),
    ({"mode": "simultaneous", "voices": ["multi-a", "../etc"], "text": "x"}, 400, "Invalid voice"),
    ({"mode": "consecutive"}, 422, "needs 'lines'"),
    ({"mode": "consecutive", "lines": [{"voice": "multi-a", "text": "x"}] * 201}, 422, ""),
    ({"mode": "consecutive", "lines": [{"voice": "ghost", "text": "x"}]}, 400, "Unknown voice"),
    ({"mode": "consecutive", "lines": [{"voice": "multi-a", "text": "x"}], "gap": 5}, 422, ""),
    ({"mode": "consecutive", "lines": [{"voice": "multi-a", "text": ""}]}, 422, ""),
    ({"mode": "chorus", "voices": ["multi-a", "multi-b"], "text": "x"}, 422, ""),
    ({"mode": "consecutive", "lines": [{"voice": "multi-a", "text": "x"}], "quality": "Nope"}, 400, "quality"),
    ({"mode": "consecutive", "lines": [{"voice": "multi-a", "text": "x"}], "advanced": {"takes": 9}}, 422, ""),
    ({"mode": "consecutive", "lines": [{"voice": "multi-a", "text": "x"}], "advanced": {"cfg": 2}}, 422, ""),
])
def test_multi_validation(client, voices, body, code, needle):
    r = client.post("/api/multi", json=body)
    assert r.status_code == code, r.text
    assert needle in r.text


def test_consecutive_line_without_speakable_text_errors(client, voices):
    evts = events(client, client.post("/api/multi", json={"mode": "consecutive", "lines": [{"voice": voices[0], "text": "   "}], "quality": "Draft"}))
    assert evts[-1]["type"] == "error" and "speakable" in evts[-1]["message"]


# ═════════ cancellation ═════════
def test_multi_queued_cancel_and_running_cancel(client, voices, engine, monkeypatch):
    from voice_cloner import api
    gate, started = threading.Event(), threading.Event()
    api.submit("blocker", lambda job: (started.set(), gate.wait(10))[0]); assert started.wait(5)
    jid = client.post("/api/multi", json={"mode": "simultaneous", "voices": voices[:2], "text": "قطار۔", "quality": "Draft"}).json()["job_id"]
    assert client.post(f"/api/jobs/{jid}/cancel").json()["status"] == "cancelled"
    gate.set()
    # running: slow every take down, cancel after the first progress step; no output folder is left behind
    real = engine.best_take
    monkeypatch.setattr(engine, "best_take", lambda *a, **k: (time.sleep(0.1), real(*a, **k))[1])
    before = set(os.listdir(engine.multi_dir())) if os.path.isdir(engine.multi_dir()) else set()
    text = " ".join(f"جملہ نمبر {i}۔" for i in range(30))
    jid = client.post("/api/multi", json={"mode": "simultaneous", "voices": voices[:2], "text": text, "quality": "Draft"}).json()["job_id"]
    job = api.JOBS[jid]
    deadline = time.time() + 5
    while not any(e.get("desc", "").startswith("multi-a") for e in job.events) and time.time() < deadline: time.sleep(0.02)
    client.post(f"/api/jobs/{jid}/cancel")
    while job.status not in api.FINAL and time.time() < deadline + 10: time.sleep(0.02)
    assert job.status == "cancelled"
    after = set(os.listdir(engine.multi_dir())) if os.path.isdir(engine.multi_dir()) else set()
    assert after == before


# ═════════ advanced overrides ═════════
def test_status_exposes_advanced_schema(client, engine):
    adv = client.get("/api/status").json()["advanced"]
    assert set(adv) == {"takes", "steps", "escalate", "split_retry"}
    assert adv["takes"]["min"] == 1 and adv["takes"]["max"] == len(engine.TAKE_SPEEDS) and adv["takes"]["default"] is None
    assert adv["takes"]["by_quality"] == {q: v[0] for q, v in engine.QUALITY.items()}
    assert adv["steps"]["by_quality"] == {q: v[1] for q, v in engine.QUALITY.items()}
    assert adv["escalate"]["type"] == "bool" and adv["escalate"]["default"] is None and adv["split_retry"]["default"] is True
    assert all(v["label"] and v["help"] for v in adv.values())


def test_gen_settings_defaults_match_today(engine):
    for q, (takes, steps) in engine.QUALITY.items():
        for fb in (True, False):
            assert engine.gen_settings(q, fb) == (takes, steps, fb and takes > 1, True)
    assert engine.gen_settings("Draft — fast preview", True, {"takes": 4, "steps": 20}) == (4, 20, True, True)
    assert engine.gen_settings("Max — slowest, cleanest", True, {"escalate": False, "split_retry": False})[2:] == (False, False)
    for bad in ({"takes": 0}, {"takes": 6}, {"steps": 100}, {"escalate": "yes"}, {"nope": 1}):
        with pytest.raises(ValueError): engine.gen_settings("Final — best quality", True, bad)


def test_advanced_overrides_reach_the_model(client, voices, fake_model):
    fake_model.calls.clear()
    result(client, client.post("/api/generate", json={"voice": voices[0], "text": "ایک۔\n\nدو۔", "quality": "Draft",
                                                      "advanced": {"takes": 4, "steps": 20, "escalate": False}}))
    assert fake_model.calls and all(c["n"] == 4 and c["steps"] == 20 for c in fake_model.calls)
    fake_model.calls.clear()
    result(client, client.post("/api/generate", json={"voice": voices[0], "text": "ایک۔", "quality": "Final"}))
    assert all(c["n"] == 3 and c["steps"] == 32 for c in fake_model.calls)              # absent → the preset, as before
    fake_model.calls.clear()
    result(client, client.post("/api/multi", json={"mode": "consecutive", "quality": "Draft", "advanced": {"takes": 2, "steps": 12},
                                                   "lines": [{"voice": voices[0], "text": "ایک۔"}, {"voice": voices[1], "text": "دو۔"}]}))
    assert len(fake_model.calls) == 2 and all(c["n"] == 2 and c["steps"] == 12 for c in fake_model.calls)
    fake_model.calls.clear()
    result(client, client.post("/api/batch", json={"voice": voices[0], "scripts": "ایک۔\n---\nدو۔", "quality": "Draft", "advanced": {"steps": 44}}))
    assert len(fake_model.calls) == 2 and all(c["steps"] == 44 for c in fake_model.calls)
    assert client.post("/api/generate", json={"voice": voices[0], "text": "x", "advanced": {"steps": 2}}).status_code == 422


def test_escalate_and_split_retry_switches(client, voices, engine, fake_model, monkeypatch):
    def red(wav, spoken, lang, ref_emb):
        engine.HEARD[id(wav)] = (wav, "")
        return engine.take_score(0.5, 0.5), 0.5, 0.5
    monkeypatch.setattr(engine, "judge", red)
    long = "یہ ایک کافی لمبا جملہ ہے، جس میں کئی الفاظ شامل ہیں اور یہ ختم ہوتا ہے۔"
    def run(adv):
        fake_model.calls.clear()
        result(client, client.post("/api/generate", json={"voice": voices[0], "text": long, "quality": "Draft", "fallback": False, "advanced": adv}))
        return [(c["n"], c["steps"]) for c in fake_model.calls]
    assert run(None) == [(1, 16)]                                         # Draft + no Auto-fix: no retries, as today
    calls = run({"escalate": True})                                       # forced on: 5 takes at +16 steps, then two halves
    assert calls[:2] == [(1, 16), (5, 32)] and calls[2:] == [(3, 32), (3, 32)]
    assert run({"escalate": True, "split_retry": False}) == [(1, 16), (5, 32)]


# ═════════ hosted studio ↔ local backend ═════════
KEY = "pairing-key-for-tests-0123456789"
K = {"X-API-Key": KEY}


def _keyed(monkeypatch, **env):
    from voice_cloner import api
    for k in ("VOICE_CLONER_API_KEY", "VOICE_CLONER_CORS", "VOICE_CLONER_UI"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("VOICE_CLONER_API_KEY", KEY)
    for k, v in env.items(): monkeypatch.setenv(k, v)
    return TestClient(api.create_app(), base_url="http://127.0.0.1:8000")


def test_hosted_origin_needs_the_key_and_keyless_mode_refuses_it(engine, monkeypatch):
    from voice_cloner import api
    c = _keyed(monkeypatch)
    ok = c.post("/api/train/stop", headers={"Origin": HOSTED, **K})
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == HOSTED
    no_key = c.post("/api/train/stop", headers={"Origin": HOSTED})
    assert no_key.status_code == 401 and no_key.headers["access-control-allow-origin"] == HOSTED     # readable error in the studio
    bad = c.options("/api/train/stop", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers
    # key-less (--no-key / test stub): the hosted studio is refused even though it is in the default list
    monkeypatch.delenv("VOICE_CLONER_API_KEY")
    c = TestClient(api.create_app(), base_url="http://127.0.0.1:8000")
    r = c.post("/api/train/stop", headers={"Origin": HOSTED})
    assert r.status_code == 403 and "access-control-allow-origin" not in r.headers and "without a key" in r.json()["detail"]
    assert c.get("/api/status", headers={"Origin": HOSTED}).status_code == 403                 # GET too, not only writes
    assert c.post("/api/train/stop", headers={"Origin": "https://voice-cloner-ten.vercel.app.evil.example"}).status_code == 403
    assert c.post("/api/train/stop", headers={"Origin": "http://localhost:3000"}).status_code == 200
    assert c.post("/api/train/stop", headers={"Origin": "http://127.0.0.1:3000"}).status_code == 200
    assert c.post("/api/train/stop").status_code == 200                                        # no Origin: scripts, curl, MCP
    assert c.get("/api/status", headers={"Host": "evil.example"}).status_code == 403          # Host check still applies


def test_private_network_preflight_header(engine, monkeypatch):
    from voice_cloner import api
    c = _keyed(monkeypatch)
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,x-session,x-api-key",
           "Access-Control-Request-Private-Network": "true"}
    ok = c.options("/api/generate", headers={"Origin": HOSTED, **pre})
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == HOSTED
    assert ok.headers["access-control-allow-private-network"] == "true"
    bad = c.options("/api/generate", headers={"Origin": "https://evil.example", **pre})
    assert "access-control-allow-private-network" not in bad.headers and "access-control-allow-origin" not in bad.headers
    plain = c.options("/api/generate", headers={"Origin": HOSTED, "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-private-network" not in plain.headers           # only when the browser asks
    monkeypatch.delenv("VOICE_CLONER_API_KEY")                                    # key-less: no PNA grant for the hosted studio
    c = TestClient(api.create_app(), base_url="http://127.0.0.1:8000")
    assert "access-control-allow-private-network" not in c.options("/api/generate", headers={"Origin": HOSTED, **pre}).headers


def test_hosted_origin_is_overridable(engine, monkeypatch):
    c = _keyed(monkeypatch, VOICE_CLONER_UI="https://my-studio.vercel.app/some/page")
    r = c.post("/api/train/stop", headers={"Origin": "https://my-studio.vercel.app", **K})
    assert r.headers.get("access-control-allow-origin") == "https://my-studio.vercel.app"
    assert "access-control-allow-origin" not in c.post("/api/train/stop", headers={"Origin": HOSTED, **K}).headers
    c = _keyed(monkeypatch, VOICE_CLONER_CORS="http://localhost:3000")             # explicit list replaces the defaults
    assert "access-control-allow-origin" not in c.post("/api/train/stop", headers={"Origin": HOSTED, **K}).headers
    assert c.post("/api/train/stop", headers={"Origin": "http://localhost:3000", **K}).headers["access-control-allow-origin"] == "http://localhost:3000"


# ═════════ QA follow-ups ═════════
def test_history_sorts_multi_by_date_not_prefix(engine, client):
    import json as _j
    def entry(stamp):
        engine.sf.write(f"{engine.HISTORY}/{stamp}.wav", np.zeros(240, np.float32), 24000)
        _j.dump({"title": stamp, "language": "ur", "voice": "v", "adapter": engine.BASE_ONLY, "duration": 0.0, "sentences": []},
                open(f"{engine.HISTORY}/{stamp}.json", "w", encoding="utf-8"))
    entry("multi-20000101-000000-000"); entry("29990101-000000-000")
    order = engine.list_history()
    assert order.index("29990101-000000-000") < order.index("multi-20000101-000000-000")
    stamps = [i["stamp"] for i in client.get("/api/history").json()["items"]]
    assert stamps.index("29990101-000000-000") < stamps.index("multi-20000101-000000-000")
    for st in ("multi-20000101-000000-000", "29990101-000000-000"):
        for ext in ("wav", "json"): os.remove(f"{engine.HISTORY}/{st}.{ext}")


def test_dialogue_total_cap(client, voices):
    r = client.post("/api/multi", json={"mode": "consecutive", "lines": [{"voice": "multi-a", "text": "x" * 2000}] * 11})
    assert r.status_code == 422 and "at most 20000 characters (now 22000)" in r.text
    at_cap = client.post("/api/multi", json={"mode": "consecutive", "lines": [{"voice": "ghost", "text": "x" * 2000}] * 10})
    assert at_cap.status_code == 400 and "Unknown voice" in at_cap.text          # 20000 exactly passes validation


def test_simultaneous_over_total_cap_is_422(client, voices):
    # 8 voices × 5000 = 40000 is the cap; the per-field max is 5000, so exceed the total with a lower per-voice cap via engine limits
    from voice_cloner import api
    old = dict(api.LIM); api.LIM["sim_total_chars"] = 9000
    try:
        r = client.post("/api/multi", json={"mode": "simultaneous", "voices": voices[:2], "text": "x" * 5000})
        assert r.status_code == 422 and "at most 9000 characters (now 2 × 5000 = 10000)" in r.text
    finally: api.LIM.clear(); api.LIM.update(old)


def test_status_exposes_multi_limits(client):
    assert client.get("/api/status").json()["multi_limits"] == {"max_voices": 8, "sim_text_chars": 5000, "sim_total_chars": 40000,
                                                                "max_lines": 200, "line_chars": 2000, "dialogue_total_chars": 20000}


def test_cancel_during_fallback_stage(client, voices, engine, monkeypatch):
    """A cancel that lands while weak parts are being redone on a fallback model stops the job before any file is written."""
    from voice_cloner import api
    def red(wav, spoken, lang, ref_emb):
        engine.HEARD[id(wav)] = (wav, ""); return engine.take_score(0.5, 0.5), 0.5, 0.5
    monkeypatch.setattr(engine, "judge", red)
    holder = {}
    real_get = engine.get_tts
    def get_tts(adapter=engine.BASE_ONLY, adapter_path=None, model=None):
        if model and model != engine.MODEL_ID and "job" in holder: holder["job"].cancelled = True   # cancel arrives during the fallback
        return real_get(adapter, adapter_path, model)
    monkeypatch.setattr(engine, "get_tts", get_tts)
    before = set(os.listdir(engine.multi_dir())) if os.path.isdir(engine.multi_dir()) else set()
    r = client.post("/api/multi", json={"mode": "consecutive", "quality": "Draft", "lines": [{"voice": voices[0], "text": "ایک۔"}, {"voice": voices[1], "text": "دو۔"}]})
    holder["job"] = api.JOBS[r.json()["job_id"]]
    evts = events(client, r)
    assert evts[-1] == {"type": "error", "message": "Cancelled"}
    assert any("Retrying" in e.get("desc", "") for e in evts)
    after = set(os.listdir(engine.multi_dir())) if os.path.isdir(engine.multi_dir()) else set()
    assert after == before


def test_bad_hosted_ui_env_is_ignored_with_a_warning(engine, monkeypatch, capsys):
    c = _keyed(monkeypatch, VOICE_CLONER_UI="foo")
    assert "VOICE_CLONER_UI='foo'" in capsys.readouterr().out
    assert c.post("/api/train/stop", headers={"Origin": HOSTED, **K}).headers["access-control-allow-origin"] == HOSTED   # default kept
    assert "access-control-allow-origin" not in c.post("/api/train/stop", headers={"Origin": "http://foo", **K}).headers


@pytest.mark.parametrize("adv", [{"takes": "3"}, {"takes": 2.0}, {"steps": "16"}, {"escalate": "yes"}, {"escalate": 1}, {"split_retry": "true"}])
def test_advanced_is_strictly_typed(client, voices, adv):
    assert client.post("/api/generate", json={"voice": voices[0], "text": "x", "advanced": adv}).status_code == 422


def test_prune_multi_keeps_newest_and_history_referenced(engine):
    import json as _j
    root = engine.multi_dir(); os.makedirs(root, exist_ok=True)
    existing = set(os.listdir(root))
    made = [f"multi-1999{i:04d}-000000-000" for i in range(5)]           # older than every real render
    for st in made: os.makedirs(os.path.join(root, st))
    _j.dump({"title": "kept"}, open(f"{engine.HISTORY}/{made[0]}.json", "w"))
    try:
        keep = len(existing) + 2                                           # newest real folders + the 2 newest fake ones
        removed = engine.prune_multi(keep)
        assert set(removed) == {made[1], made[2]}                          # made[0] is still used by history
        left = set(os.listdir(root))
        assert {made[0], made[3], made[4]} <= left and existing <= left
    finally:
        os.remove(f"{engine.HISTORY}/{made[0]}.json")
        for st in made: shutil.rmtree(os.path.join(root, st), ignore_errors=True)


def test_render_prunes_old_folders(client, voices, engine, monkeypatch):
    root = engine.multi_dir(); os.makedirs(root, exist_ok=True)
    old = "multi-19000101-000000-000"; os.makedirs(os.path.join(root, old))
    monkeypatch.setattr(engine, "MULTI_KEEP", 1)
    res, _ = result(client, client.post("/api/multi", json={"mode": "simultaneous", "voices": voices[:2], "text": "ایک۔", "quality": "Draft"}))
    assert not os.path.exists(os.path.join(root, old)) and os.path.isdir(engine.multi_dir(res["stamp"]))
