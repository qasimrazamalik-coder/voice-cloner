"""Security hardening: pairing key, signed links, lockout, job cap, response headers, log scrubbing, consent,
AI-disclosure metadata, blocked phrases and the CLI start-up rules. CPU stubs only (see conftest)."""
import io, json, logging, os, stat, struct, subprocess, sys, tempfile, threading, time, wave, zipfile

import numpy as np
import pytest

pytest.importorskip("fastapi"); pytest.importorskip("httpx"); pytest.importorskip("multipart")
from fastapi.testclient import TestClient

WAV = b"RIFF....WAVE"
KEY = "test-pairing-key-0123456789abcdef"
K = {"X-API-Key": KEY}
HOSTED = "https://voice-cloner-ten.vercel.app"


def keyed_app(monkeypatch, **env):
    from voice_cloner import api
    for k in ("VOICE_CLONER_CORS", "VOICE_CLONER_UI"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("VOICE_CLONER_API_KEY", KEY)
    for k, v in env.items(): monkeypatch.setenv(k, v)
    return api.create_app()


def keyless_app(monkeypatch):
    from voice_cloner import api
    for k in ("VOICE_CLONER_API_KEY", "VOICE_CLONER_CORS", "VOICE_CLONER_UI"): monkeypatch.delenv(k, raising=False)
    return api.create_app()


def events(client, resp, headers=None):
    assert resp.status_code == 200, resp.text
    out = []
    with client.stream("GET", f"/api/jobs/{resp.json()['job_id']}/events", headers=headers or {}) as r:
        for line in r.iter_lines():
            if line.startswith("data: "): out.append(json.loads(line[6:]))
    return out


def done(client, resp, headers=None):
    ev = events(client, resp, headers)[-1]
    assert ev["type"] == "done", ev
    return ev["result"]


@pytest.fixture(scope="module")
def plain(engine):
    """Key-less client (like the test stub) with a voice and one render."""
    from voice_cloner import api
    old = {k: os.environ.pop(k, None) for k in ("VOICE_CLONER_API_KEY", "VOICE_CLONER_CORS", "VOICE_CLONER_UI")}
    c = TestClient(api.create_app())
    for k, v in old.items():
        if v is not None: os.environ[k] = v
    r = c.post("/api/voices", data={"name": "secvoice", "language": "Urdu", "ref_text": "میرا نام علی ہے۔", "consent": "true"},
               files={"file": ("ref.wav", WAV, "audio/wav")})
    done(c, r)
    res = done(c, c.post("/api/generate", json={"voice": "secvoice", "text": "پہلا جملہ۔ دوسرا جملہ۔", "quality": "Draft"}))
    c.stamp = res["stamp"]
    return c


# ═════════════ A. pairing key ═════════════
def test_key_is_persisted_reused_rotated_and_private(tmp_path):
    from voice_cloner import launch
    home = tmp_path / "new-home"                                      # created on demand
    k1, path, created = launch.load_or_create_key(str(home))
    assert created and len(k1) >= 32 and open(path).read().strip() == k1 and path == str(home / ".api_key")
    if os.name != "nt": assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    k2, _, created2 = launch.load_or_create_key(str(home))
    assert k2 == k1 and not created2                                  # reused on later runs
    k3, _, created3 = launch.load_or_create_key(str(home), rotate=True)
    assert k3 != k1 and created3 and launch.read_key(str(home)) == k3  # --new-key
    if os.name != "nt":
        os.chmod(path, 0o644); launch.load_or_create_key(str(home))
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600            # a loosened file is tightened again
    open(path, "w").write("short\n")
    k4, _, created4 = launch.load_or_create_key(str(home))
    assert created4 and k4 != "short"                                 # a damaged key file is replaced
    assert not [f for f in os.listdir(home) if ".tmp" in f]


def _run_cli(engine, monkeypatch, argv, env=None):
    import types
    from voice_cloner import __main__ as cli, launch
    seen, opened = {}, []
    fake = types.ModuleType("uvicorn"); fake.run = lambda app, **kw: seen.update(app=app, **kw)
    monkeypatch.setitem(sys.modules, "uvicorn", fake)
    monkeypatch.setattr(launch, "wait_and_open", lambda url, host, port: opened.append((url, host, port)))
    for k in ("VOICE_CLONER_API_KEY", "VOICE_CLONER_UI", "VOICE_CLONER_CORS"):
        monkeypatch.setenv(k, "x"); monkeypatch.delenv(k)          # restored to "unset" after the test
    for k, v in (env or {}).items(): monkeypatch.setenv(k, v)
    cli.main(argv)
    return seen, opened


@pytest.fixture
def fresh_key(engine):
    path = os.path.join(engine.HOME, ".api_key")
    if os.path.exists(path): os.remove(path)
    yield path
    if os.path.exists(path): os.remove(path)


def test_cli_api_prints_connect_link_and_uses_saved_key(engine, monkeypatch, capsys, fresh_key):
    seen, opened = _run_cli(engine, monkeypatch, ["api", "--port", "8123", "--open"])
    out = capsys.readouterr().out
    key = open(fresh_key).read().strip()
    import re as _re
    m = _re.search(r"Connect link  : (\S+)", out)
    link = m.group(1)
    assert link.startswith(f"{HOSTED}/#api=http%3A%2F%2F127.0.0.1%3A8123&pair=") and key not in link   # one-time code, never the key
    assert f"API key       : {key}" in out and "Local address : http://127.0.0.1:8123" in out   # key still shown for manual entry
    assert "Keep this key private" in out and fresh_key in out
    assert opened == [(link, "127.0.0.1", 8123)]                       # --open opens the same link once the API is up
    assert seen["port"] == 8123 and "log_config" in seen and seen["proxy_headers"] is False
    from voice_cloner import api
    code = link.rsplit("pair=", 1)[1]
    assert api.redeem_pair_code(code) == "ok" and api.redeem_pair_code(code) == "used"
    assert os.environ["VOICE_CLONER_API_KEY"] == key
    _run_cli(engine, monkeypatch, ["api"])                             # second run: same key
    assert open(fresh_key).read().strip() == key and key in capsys.readouterr().out
    _run_cli(engine, monkeypatch, ["api", "--new-key"])                # rotation
    assert open(fresh_key).read().strip() != key


def test_cli_respects_ui_env_and_env_key(engine, monkeypatch, capsys, fresh_key):
    _run_cli(engine, monkeypatch, ["api", "--port", "9000"], {"VOICE_CLONER_UI": "https://mine.example/app", "VOICE_CLONER_API_KEY": "env-key-0123456789abcdef"})
    out = capsys.readouterr().out
    assert "https://mine.example/#api=http%3A%2F%2F127.0.0.1%3A9000&pair=" in out and "API key       : env-key-0123456789abcdef" in out
    assert "VOICE_CLONER_API_KEY environment variable" in out and not os.path.exists(fresh_key)
    _run_cli(engine, monkeypatch, ["api"], {"VOICE_CLONER_UI": ""})    # empty: no hosted studio, no link
    out = capsys.readouterr().out
    assert "Connect link" not in out and "Settings" in out


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "::"])
def test_cli_no_key_refused_off_loopback(engine, monkeypatch, host, fresh_key):
    with pytest.raises(SystemExit) as e:
        _run_cli(engine, monkeypatch, ["api", "--no-key", "--host", host])
    assert "without a key" in str(e.value) and not os.path.exists(fresh_key)


def test_cli_no_key_on_loopback_runs_keyless(engine, monkeypatch, capsys, fresh_key):
    seen, _ = _run_cli(engine, monkeypatch, ["api", "--no-key"], {"VOICE_CLONER_API_KEY": "set-but-ignored-0123456789"})
    assert "VOICE_CLONER_API_KEY" not in os.environ and not os.path.exists(fresh_key)
    assert "NO KEY" in capsys.readouterr().out
    assert seen["app"].title == "Voice Cloner API"
    with pytest.raises(SystemExit): _run_cli(engine, monkeypatch, ["api", "--no-key", "--new-key"])


def test_cli_non_loopback_with_key_is_allowed(engine, monkeypatch, capsys, fresh_key):
    seen, _ = _run_cli(engine, monkeypatch, ["api", "--host", "0.0.0.0"])
    assert seen["host"] == "0.0.0.0" and os.environ["VOICE_CLONER_API_KEY"] and "network" in capsys.readouterr().out


def test_health_reveals_nothing_sensitive(monkeypatch):
    c = TestClient(keyed_app(monkeypatch))
    h = c.get("/api/health")
    assert h.status_code == 200 and set(h.json()) == {"ok", "auth_required", "version"} and h.json()["auth_required"] is True
    assert KEY not in h.text


def test_keyless_mode_only_answers_this_computer(monkeypatch):
    app = keyless_app(monkeypatch)
    lan = TestClient(app, client=("192.168.1.50", 5000))
    r = lan.get("/api/status")
    assert r.status_code == 403 and "only answers this computer" in r.json()["detail"]
    assert TestClient(app, client=("127.0.0.1", 5000)).get("/api/voices").status_code == 200
    assert TestClient(app, client=("::1", 5000)).get("/api/voices").status_code == 200


def test_keyed_mode_needs_the_key_and_hosted_origin_works(monkeypatch):
    c = TestClient(keyed_app(monkeypatch), client=("192.168.1.50", 5000))       # with a key, LAN clients are fine
    assert c.get("/api/voices").status_code == 401
    assert c.get("/api/voices", headers={"X-API-Key": "nope"}).status_code == 401
    r = c.get("/api/voices", headers={**K, "Origin": HOSTED})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == HOSTED


# ═════════════ B. signed links ═════════════
def test_sign_and_use_signed_urls(monkeypatch, plain):
    from voice_cloner import api
    c = TestClient(keyed_app(monkeypatch))
    wav = f"/api/history/{plain.stamp}/wav"
    r = c.post("/api/sign", json={"paths": [wav, "/api/voices/secvoice/audio", f"/api/history/{plain.stamp}/export?format=wav"]}, headers=K)
    assert r.status_code == 200, r.text
    body = r.json(); urls = body["urls"]
    assert body["exp"] - time.time() == pytest.approx(3600, abs=5)
    u = urls[wav]
    assert u.startswith(wav + "?sig=") and "&exp=" in u and KEY not in u
    got = c.get(u)                                                    # no header: the signature is enough
    assert got.status_code == 200 and got.headers["content-type"] == "audio/wav"
    assert c.head(u).status_code in (200, 405)                        # HEAD accepted by auth (route may not allow HEAD)
    exp_url = urls[f"/api/history/{plain.stamp}/export?format=wav"]
    assert exp_url.startswith(f"/api/history/{plain.stamp}/export?format=wav&sig=") and c.get(exp_url).status_code == 200
    # bound to that exact path
    sig_part = u.split("?", 1)[1]
    assert c.get(f"/api/history/{plain.stamp}/srt?{sig_part}").status_code == 401
    assert c.get("/api/voices?" + sig_part).status_code == 401
    # tampered / expired / not for writes
    tampered = u.replace("sig=", "sig=A") if "sig=A" not in u else u.replace("sig=A", "sig=B")
    assert c.get(tampered).status_code == 401
    past = int(time.time()) - 10
    old = f"{wav}?sig={api.sign_token(KEY, 'GET', wav, past)}&exp={past}"
    r = c.get(old); assert r.status_code == 401 and "expired" in r.json()["detail"]
    assert c.post(f"/api/train/stop?{sig_part}").status_code == 401
    other = f"{wav}?sig={api.sign_token('another-key-entirely-123456', 'GET', wav, past + 3600)}&exp={past + 3600}"
    assert c.get(other).status_code == 401


def test_sign_validation_ttl_and_single_path(monkeypatch, plain):
    c = TestClient(keyed_app(monkeypatch))
    assert c.post("/api/sign", json={"paths": ["/api/voices"]}).status_code == 401              # signing itself needs the key
    one = c.post("/api/sign", json={"path": "/api/voices", "expires_in": 120}, headers=K).json()
    assert one["url"].startswith("/api/voices?sig=") and one["exp"] - time.time() == pytest.approx(120, abs=5)
    assert c.get(one["url"]).status_code == 200
    for bad in ("/etc/passwd", "https://evil.example/api/voices", "/api/train/stop", "/api/sign", "/api/../api/voices", "/api/nope/x/y/z"):
        assert c.post("/api/sign", json={"paths": [bad]}, headers=K).status_code == 400, bad
    assert c.post("/api/sign", json={"paths": ["/api/voices"] * 201}, headers=K).status_code == 422
    assert c.post("/api/sign", json={"paths": ["/api/voices"], "expires_in": 25 * 3600}, headers=K).status_code == 422
    assert c.post("/api/sign", json={}, headers=K).status_code == 400


def test_job_events_are_signable(monkeypatch, engine):
    c = TestClient(keyed_app(monkeypatch))
    jid = c.post("/api/selftest", headers=K).json()["job_id"]
    u = c.post("/api/sign", json={"path": f"/api/jobs/{jid}/events"}, headers=K).json()["url"]
    with c.stream("GET", u + "&after=0") as r:                        # extra query params (after=) are fine
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        assert any(l.startswith("data: ") for l in r.iter_lines())


def test_sign_in_keyless_mode_returns_plain_paths(monkeypatch):
    c = TestClient(keyless_app(monkeypatch))
    r = c.post("/api/sign", json={"paths": ["/api/voices?key=old"]}).json()
    assert r == {"urls": {"/api/voices?key=old": "/api/voices"}, "exp": None}


def test_key_in_url_still_works_but_is_deprecated(monkeypatch, caplog):
    c = TestClient(keyed_app(monkeypatch))
    with caplog.at_level(logging.WARNING, logger="voice_cloner.api"):
        assert c.get(f"/api/voices?key={KEY}").status_code == 200
        assert c.get(f"/api/voices?key={KEY}").status_code == 200
        assert c.get("/api/voices?key=wrong").status_code == 401
    warns = [r for r in caplog.records if "deprecated" in r.getMessage()]
    assert len(warns) == 1 and KEY not in caplog.text                 # warned once, key never logged


# ═════════════ C. abuse guardrails ═════════════
def test_lockout_after_ten_wrong_keys_then_reset(monkeypatch, caplog):
    from voice_cloner import api
    monkeypatch.setattr(api, "LOCKOUT_SECONDS", 1)
    c = TestClient(keyed_app(monkeypatch), client=("10.1.2.3", 4000))
    other = TestClient(c.app, client=("10.9.9.9", 4000))
    for _ in range(5): assert c.get("/api/voices", headers=K).status_code == 200      # correct keys never count
    for _ in range(3): assert c.get("/api/voices").status_code == 401                 # a missing key does not count either
    with caplog.at_level(logging.WARNING, logger="voice_cloner.api"):
        for i in range(9): assert c.get("/api/voices", headers={"X-API-Key": f"bad{i}"}).status_code == 401
        assert c.get("/api/voices", headers={"X-API-Key": "bad-10"}).status_code == 401
    r = c.get("/api/voices", headers={"X-API-Key": "still-wrong"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1                # wrong keys are refused outright while locked
    assert c.get("/api/voices").status_code == 401                                     # missing key: plain 401
    assert c.get("/api/voices", headers=K).status_code == 200                          # the right key always passes (no lock-out DoS)
    assert c.get(f"/api/voices?key={KEY}").status_code == 200
    assert "Too many wrong API keys" in caplog.text and "bad" not in caplog.text and KEY not in caplog.text
    assert other.get("/api/voices", headers={"X-API-Key": "x"}).status_code == 401    # per client address
    assert c.get("/api/health").status_code == 200                                     # health stays open
    time.sleep(1.1)
    assert c.get("/api/voices", headers={"X-API-Key": "wrong"}).status_code == 401    # lock expired


def test_bad_signatures_count_towards_lockout(monkeypatch):
    c = TestClient(keyed_app(monkeypatch), client=("10.4.4.4", 1))
    for i in range(10): c.get(f"/api/voices?sig=forged{i}&exp={int(time.time()) + 60}")
    assert c.get("/api/voices?sig=forged&exp=1").status_code == 429
    assert c.get("/api/voices", headers=K).status_code == 200


def test_per_client_job_cap(monkeypatch, engine):
    from voice_cloner import api
    gate = threading.Event()
    monkeypatch.setattr(engine, "self_test", lambda: gate.wait(20) and "ok")
    monkeypatch.setenv("VOICE_CLONER_MAX_JOBS_PER_CLIENT", "2")
    app = keyed_app(monkeypatch)
    a, b = TestClient(app, client=("10.0.0.1", 1)), TestClient(app, client=("10.0.0.2", 1))
    try:
        j1 = a.post("/api/selftest", headers=K); j2 = a.post("/api/selftest", headers=K)
        assert j1.status_code == j2.status_code == 200
        r = a.post("/api/selftest", headers=K)
        assert r.status_code == 429 and "limit 2 per client" in r.json()["detail"] and r.headers["Retry-After"]
        before = {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("vc_up_")}
        up = a.post("/api/voices", headers=K, data={"name": "capped", "consent": "true"}, files={"file": ("r.wav", WAV, "audio/wav")})
        assert up.status_code == 429
        assert {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("vc_up_")} <= before   # upload folder removed again
        jb = b.post("/api/selftest", headers=K)                                          # another client is not blocked
        assert jb.status_code == 200
    finally:
        gate.set()
    for j in (j1, j2, jb): done(a, j, K)
    assert a.post("/api/selftest", headers=K).status_code == 200                         # free again once they finished


def test_security_headers_everywhere(monkeypatch, plain):
    c = TestClient(keyed_app(monkeypatch))
    for r in (c.get("/api/voices", headers=K), c.get("/api/voices"), c.get("/api/health")):
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store"
    wav = c.get(f"/api/history/{plain.stamp}/wav", headers=K)
    assert wav.headers["x-content-type-options"] == "nosniff" and "attachment" not in wav.headers.get("content-disposition", "")
    srt = c.get(f"/api/history/{plain.stamp}/srt", headers=K)
    assert srt.headers["content-disposition"].startswith("attachment")
    from voice_cloner import api
    from starlette.responses import Response
    for ctype, path in (("application/zip", "/api/x/y.zip"), ("text/plain; charset=utf-8", "/api/multi/s/dialogue.txt")):
        h = api.harden(Response(b"x", media_type=ctype), path).headers
        assert h["content-disposition"] == f'attachment; filename="{path.rsplit("/", 1)[1]}"'
    assert "content-disposition" not in api.harden(Response(b"x", media_type="audio/mpeg"), "/api/a.mp3").headers


def test_access_log_scrubbing():
    from voice_cloner import launch
    rec = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                            ("127.0.0.1:5", "GET", f"/api/voices?key={KEY}&sig=abc123&exp=99&session=s1", "1.1", 200), None)
    assert launch.ScrubSecrets().filter(rec)
    line = rec.getMessage()
    assert KEY not in line and "abc123" not in line and "key=***" in line and "sig=***" in line and "session=s1" in line
    cfg = launch.uvicorn_log_config()
    assert all("scrub_secrets" in h["filters"] for h in cfg["handlers"].values())
    logging.config.dictConfig(cfg)                                    # the config is valid
    access = logging.getLogger("uvicorn.access")
    buf = io.StringIO(); h = logging.StreamHandler(buf); h.addFilter(launch.ScrubSecrets()); access.addHandler(h)
    try: access.info('%s - "%s %s"', "c", "GET", f"/api/x?key={KEY}")
    finally: access.removeHandler(h)
    assert KEY not in buf.getvalue()


import logging.config  # noqa: E402  (used above)


# ═════════════ D. consent ═════════════
def test_consent_required_stored_and_listed(plain, engine):
    r = plain.post("/api/voices", data={"name": "noconsent"}, files={"file": ("r.wav", WAV, "audio/wav")})
    assert r.status_code == 400 and "consent=true" in r.json()["detail"]
    assert plain.post("/api/voices", data={"name": "noconsent", "consent": "false"}, files={"file": ("r.wav", WAV, "audio/wav")}).status_code == 400
    meta = json.load(open(os.path.join(engine.VOICES, "secvoice", "meta.json")))
    assert meta["consent"] is True and meta["consent_at"].endswith("Z")
    # a voice from before this release (no meta.json) keeps working and is listed without consent
    legacy = os.path.join(engine.VOICES, "legacyvoice"); os.makedirs(legacy, exist_ok=True)
    engine.sf.write(os.path.join(legacy, "ref.wav"), np.zeros(24000, np.float32), 24000)
    lst = plain.get("/api/voices").json()
    assert lst["consent"]["secvoice"] is True and lst["consent"]["legacyvoice"] is False and "legacyvoice" in lst["voices"]
    assert plain.get("/api/voices/secvoice").json()["consent"] is True
    assert plain.get("/api/voices/legacyvoice").json()["consent"] is False
    done(plain, plain.post("/api/generate", json={"voice": "legacyvoice", "text": "ٹیسٹ۔", "quality": "Draft"}))


def test_consent_on_import_promote_and_dataset(plain, engine):
    z = plain.get("/api/voices/secvoice/export")
    r = plain.post("/api/voices/import", data={"overwrite": "true"}, files={"file": ("voice-imp.zip", z.content, "application/zip")})
    assert r.status_code == 400 and "consent" in r.json()["detail"]
    r = plain.post("/api/voices/import", data={"overwrite": "true", "consent": "true"}, files={"file": ("voice-imp.zip", z.content, "application/zip")})
    assert r.status_code == 200 and engine.voice_meta(r.json()["name"])["consent"] is True
    assert plain.post("/api/captures/whatever/promote", json={"name": "x"}).status_code == 400
    r = plain.post("/api/datasets/prepare", data={"name": "ds"}, files=[("files", ("a.wav", WAV, "audio/wav"))])
    assert r.status_code == 400 and "consent" in r.json()["detail"]


# ═════════════ D. AI disclosure ═════════════
def _data_chunk(b):
    pos = 12
    while pos + 8 <= len(b):
        cid, size = b[pos:pos + 4], struct.unpack("<I", b[pos + 4:pos + 8])[0]
        if cid == b"data": return b[pos + 8:pos + 8 + size]
        pos += 8 + size + (size & 1)


def test_wav_tag_keeps_audio_identical_and_decodes():
    from voice_cloner import audiotools as A, disclosure as D, __version__
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes((np.arange(2401) % 300).astype("<i2").tobytes())
    raw = buf.getvalue()
    tagged = D.tag_wav_bytes(raw, "Ali")
    assert _data_chunk(tagged) == _data_chunk(raw) and tagged[:4] == b"RIFF"
    assert struct.unpack("<I", tagged[4:8])[0] == len(tagged) - 8
    info = D.read_wav_info(tagged)
    assert info["ICMT"] == "AI-generated with Voice Cloner (voice: Ali)" and info["ISFT"] == f"Voice Cloner {__version__}"
    with wave.open(io.BytesIO(tagged)) as w: assert w.getnframes() == 2401
    p = os.path.join(tempfile.mkdtemp(), "t.wav"); open(p, "wb").write(tagged)
    assert len(A.read_wav(p)[0]) == 2401
    again = D.tag_wav_bytes(tagged, "Sara")                           # re-tagging replaces, never duplicates
    assert D.read_wav_info(again)["ICMT"].endswith("(voice: Sara)") and again.count(b"ICMT") == 1
    assert D.tag_wav_bytes(b"not a wav", "x") == b"not a wav"


def test_mp3_tag_merges_and_keeps_audio():
    from voice_cloner import disclosure as D
    frames = b"\xff\xfb\x90\x00" + b"\x00" * 413
    tagged = D.tag_mp3_bytes(frames, "Ali")
    assert tagged.endswith(frames) and tagged[:3] == b"ID3"
    t = D.read_id3(tagged)
    assert t["COMM"] == "AI-generated with Voice Cloner (voice: Ali)" and t["TSSE"].startswith("Voice Cloner ")
    # an existing v2.4 tag keeps its other frames
    tit2 = b"\x03" + "Title".encode()
    old = b"ID3\x04\x00\x00" + D._syncsafe(10 + len(tit2)) + b"TIT2" + D._syncsafe(len(tit2)) + b"\x00\x00" + tit2
    merged = D.tag_mp3_bytes(old + frames, "B")
    m = D.read_id3(merged)
    assert m["TIT2"] == "Title" and m["COMM"].endswith("(voice: B)") and merged.endswith(frames) and merged[3] == 4
    assert D.read_id3(D.tag_mp3_bytes(merged, "C"))["COMM"].endswith("(voice: C)")


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs ffmpeg")
def test_real_mp3_export_is_tagged_and_still_decodes(tmp_path):
    from voice_cloner import audiotools as A, disclosure as D
    x = (np.sin(np.linspace(0, 600, 24000)) * 0.3).astype(np.float32)
    dest = str(tmp_path / "o.mp3")
    A.encode_file(x, 24000, "mp3", dest, metadata={"title": "T", "voice": "Ali"})
    t = D.read_id3(dest)
    assert t["COMM"] == "AI-generated with Voice Cloner (voice: Ali)" and t["TSSE"].startswith("Voice Cloner") and t.get("TIT2") == "T"
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", dest, "-f", "s16le", "-ac", "1", "-"], capture_output=True, check=True).stdout
    assert len(pcm) > 20000


def test_generated_files_carry_the_disclosure(plain, engine):
    from voice_cloner import disclosure as D
    wav = os.path.join(engine.HISTORY, plain.stamp + ".wav")
    assert D.read_wav_info(wav)["ICMT"] == "AI-generated with Voice Cloner (voice: secvoice)"
    assert D.read_id3(os.path.join(engine.HISTORY, plain.stamp + ".mp3"))["COMM"].endswith("(voice: secvoice)")
    meta = json.load(open(os.path.join(engine.HISTORY, plain.stamp + ".json"), encoding="utf-8"))
    assert meta["ai_generated"] is True
    assert D.read_wav_info(plain.get(f"/api/history/{plain.stamp}/export?format=wav").content)["ICMT"].startswith("AI-generated")
    assert D.read_wav_info(plain.get("/api/session/parts/1/audio").content)["ICMT"].startswith("AI-generated with Voice Cloner (voice: ")
    fx = plain.post("/api/effects/apply", json={"stamp": plain.stamp, "chain": [{"type": "gain", "db": -3}]})
    assert fx.status_code == 200, fx.text
    assert D.read_wav_info(os.path.join(engine.HISTORY, fx.json()["stamp"] + ".wav"))["ICMT"].endswith("(voice: secvoice)")
    with zipfile.ZipFile(io.BytesIO(plain.get(f"/api/history/{plain.stamp}/bundle?formats=wav").content)) as z:
        wavs = [n for n in z.namelist() if n.endswith(".wav")]
        assert wavs and all(D.read_wav_info(z.read(n)).get("ICMT", "").startswith("AI-generated") for n in wavs)


def test_multi_outputs_carry_the_disclosure(plain, engine):
    from voice_cloner import disclosure as D
    r = plain.post("/api/voices", data={"name": "secvoice2", "consent": "true", "ref_text": "میرا نام سارہ ہے۔"}, files={"file": ("r.wav", WAV, "audio/wav")})
    done(plain, r)
    res = done(plain, plain.post("/api/multi", json={"mode": "consecutive", "quality": "Draft",
                                                     "lines": [{"voice": "secvoice", "text": "ایک۔"}, {"voice": "secvoice2", "text": "دو۔"}]}))
    d = engine.multi_dir(res["stamp"])
    for f in os.listdir(d):
        if f.endswith(".wav"): assert D.read_wav_info(os.path.join(d, f))["ICMT"].startswith("AI-generated"), f
    assert D.read_wav_info(os.path.join(d, res["lines"][1]["file"].rsplit("/", 1)[1]))["ICMT"].endswith("(voice: secvoice2)")
    meta = json.load(open(os.path.join(engine.HISTORY, res["stamp"] + ".json"), encoding="utf-8"))
    assert meta["ai_generated"] is True


# ═════════════ D. blocked phrases ═════════════
def test_blocked_phrases(plain, monkeypatch, tmp_path):
    lst = tmp_path / "blocked.txt"; lst.write_text("# org policy\nTransfer   the Money\n\n", encoding="utf-8")
    body = {"voice": "secvoice", "quality": "Draft"}
    monkeypatch.delenv("VOICE_CLONER_BLOCKED_PHRASES", raising=False)
    assert plain.post("/api/generate", json={**body, "text": "please transfer the money"}).status_code == 200    # off by default
    monkeypatch.setenv("VOICE_CLONER_BLOCKED_PHRASES", str(lst))
    r = plain.post("/api/generate", json={**body, "text": "Please TRANSFER the\nmoney now"})
    assert r.status_code == 400 and "blocked" in r.json()["detail"]
    assert plain.post("/api/live", json={"voice": "secvoice", "text": "transfer the money"}).status_code == 400
    assert plain.post("/api/speak", json={"text": "transfer the money"}).status_code == 400
    assert plain.post("/api/batch", json={**body, "scripts": "ok\n\ntransfer the money"}).status_code == 400
    assert plain.post("/api/multi", json={"mode": "consecutive", "lines": [{"voice": "secvoice", "text": "transfer the money"}]}).status_code == 400
    ok = plain.post("/api/generate", json={**body, "text": "a harmless sentence"})
    assert ok.status_code == 200; done(plain, ok)
    monkeypatch.setenv("VOICE_CLONER_BLOCKED_PHRASES", str(tmp_path / "missing.txt"))          # unreadable list: fail closed
    assert plain.post("/api/generate", json={**body, "text": "anything"}).status_code == 503
