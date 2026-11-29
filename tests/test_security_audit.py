"""Fixes from the independent security audit: lockout DoS (M2), model/adapter allow-list (M3), Gradio login + consent (M4),
Host check with a key (M5), exp parsing (L6), candidate consent (L7), blocklist normalisation + heard text (L8), signed
query (L9), proxy headers (L10), docs off, key-less cross-site, log scrubbing, ID3 TXXX, one-time pairing codes (P)."""
import json, logging, os, sys, threading, time, types

import numpy as np
import pytest

pytest.importorskip("fastapi"); pytest.importorskip("httpx"); pytest.importorskip("multipart")
from fastapi.testclient import TestClient

WAV = b"RIFF....WAVE"
KEY = "audit-pairing-key-0123456789abcdef"
K = {"X-API-Key": KEY}
HOSTED = "https://voice-cloner-ten.vercel.app"
XSITE = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors"}


def keyed(monkeypatch, client=("testclient", 50000), **env):
    from voice_cloner import api
    for k in ("VOICE_CLONER_CORS", "VOICE_CLONER_UI", "VOICE_CLONER_ALLOWED_HOSTS"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("VOICE_CLONER_API_KEY", KEY)
    for k, v in env.items(): monkeypatch.setenv(k, v)
    return TestClient(api.create_app(), client=client)


def keyless(monkeypatch):
    from voice_cloner import api
    for k in ("VOICE_CLONER_API_KEY", "VOICE_CLONER_CORS", "VOICE_CLONER_UI", "VOICE_CLONER_ALLOWED_HOSTS"): monkeypatch.delenv(k, raising=False)
    return TestClient(api.create_app())


def events(c, r, headers=None):
    assert r.status_code == 200, r.text
    out = []
    with c.stream("GET", f"/api/jobs/{r.json()['job_id']}/events", headers=headers or {}) as s:
        for line in s.iter_lines():
            if line.startswith("data: "): out.append(json.loads(line[6:]))
    return out


@pytest.fixture(scope="module")
def plain(engine):
    from voice_cloner import api
    old = {k: os.environ.pop(k, None) for k in ("VOICE_CLONER_API_KEY", "VOICE_CLONER_CORS", "VOICE_CLONER_UI")}
    c = TestClient(api.create_app())
    for k, v in old.items():
        if v is not None: os.environ[k] = v
    r = c.post("/api/voices", data={"name": "auditvoice", "consent": "true", "ref_text": "میرا نام علی ہے۔"}, files={"file": ("r.wav", WAV, "audio/wav")})
    assert events(c, r)[-1]["type"] == "done"
    return c


# ═════════ M2 lockout DoS ═════════
def test_cross_site_no_cors_failures_do_not_lock_the_owner_out(monkeypatch):
    c = keyed(monkeypatch, client=("10.7.0.1", 1))
    for i in range(30):                                                # <img src=/api/status?key=wrong> from any web page
        assert c.get(f"/api/status?key=wrong{i}", headers=XSITE).status_code == 401
    assert c.get("/api/voices", headers={"X-API-Key": "typo"}).status_code == 401        # not locked: still a 401, not 429
    # with an Origin (a real CORS request) or without Sec-Fetch headers (curl), failures do count
    for i in range(10): c.get(f"/api/voices?key=bad{i}", headers={**XSITE, "Origin": "https://evil.example"})
    assert c.get("/api/voices", headers={"X-API-Key": "typo"}).status_code == 429


def test_valid_signature_passes_during_lockout(monkeypatch):
    c = keyed(monkeypatch, client=("10.7.0.2", 1))
    url = c.post("/api/sign", json={"path": "/api/voices"}, headers=K).json()["url"]
    for i in range(10): c.get("/api/voices", headers={"X-API-Key": f"bad{i}"})
    assert c.get("/api/voices", headers={"X-API-Key": "bad"}).status_code == 429
    assert c.get(url).status_code == 200 and c.get("/api/voices", headers=K).status_code == 200


# ═════════ M3 model / adapter allow-list ═════════
@pytest.mark.parametrize("field,value", [("model", "evil-org/backdoored-model"), ("model", "/tmp/ckpt"), ("model", "../../x"),
                                         ("adapter", "../../../etc"), ("adapter", "nonexistent"), ("adapter", "/abs/path")])
def test_unknown_models_and_adapters_are_refused(plain, field, value):
    base = {"voice": "auditvoice", "language": "Urdu", "quality": "Draft", field: value}
    for path, body in (("/api/generate", {**base, "text": "ایک"}), ("/api/batch", {**base, "scripts": "ایک"}),
                       ("/api/live", {**base, "text": "ایک"}),
                       ("/api/multi", {**base, "mode": "consecutive", "lines": [{"voice": "auditvoice", "text": "ایک"}]}),
                       ("/api/eval", {**base})):
        r = plain.post(path, json=body)
        assert r.status_code == 400 and f"Unknown {field}" in r.json()["detail"], (path, r.text)
    r = plain.post("/api/live/speak", data={"voice": "auditvoice", field: value}, files={"file": ("a.wav", WAV, "audio/wav")})
    assert r.status_code == 400 and f"Unknown {field}" in r.json()["detail"]


def test_registered_models_still_work(plain, engine):
    label = next(iter(engine.MODELS))
    for m in (engine.AUTO, label, engine.MODELS[label]["id"]):
        r = plain.post("/api/generate", json={"voice": "auditvoice", "text": "ایک۔", "quality": "Draft", "model": m, "adapter": engine.BASE_ONLY})
        assert events(plain, r)[-1]["type"] == "done"
    r = plain.post("/api/eval", json={"voice": "auditvoice", "limit": 1})        # the defaults are valid choices now
    assert r.status_code == 200


def test_engine_rejects_adapter_paths(engine):
    for bad in ("../x", "a/b", "a\\b", "..", "C:evil", "x..y"):
        assert not engine.valid_adapter_name(bad)
        with pytest.raises(ValueError, match="Invalid adapter"): engine.get_tts(bad)
    assert engine.valid_adapter_name("my_voice-2")


# ═════════ M4 Gradio app ═════════
def test_gradio_login_only_when_reachable_from_others(built_app, engine, monkeypatch, capsys):
    app_mod, _, _ = built_app
    monkeypatch.setenv("VOICE_CLONER_API_KEY", "x"); monkeypatch.delenv("VOICE_CLONER_API_KEY")
    key_file = os.path.join(engine.HOME, ".api_key")
    try:
        assert "auth" not in app_mod.launch()                                       # local loopback use stays simple
        assert "auth" not in app_mod.launch(server_name="127.0.0.1")
        kw = app_mod.launch(share=True)
        key = open(key_file).read().strip()
        assert kw["auth"] == ("voice", key) and key in capsys.readouterr().out
        assert app_mod.launch(server_name="0.0.0.0")["auth"] == ("voice", key)
        monkeypatch.setenv("VOICE_CLONER_API_KEY", "env-key-for-gradio-12345")
        assert app_mod.launch(share=True)["auth"] == ("voice", "env-key-for-gradio-12345")
    finally:
        if os.path.exists(key_file): os.remove(key_file)


def test_gradio_consent_and_blocklist(built_app, engine, monkeypatch, tmp_path, ref_clip):
    from voice_cloner.guardrails import GuardrailError
    app_mod, _, events_ = built_app
    with pytest.raises(GuardrailError, match="consent"): app_mod.save_voice_run("g1", ref_clip, "", "Urdu", False)
    with pytest.raises(GuardrailError, match="consent"): list(app_mod.prep_run("g1", "Urdu", [ref_clip], False, 3, 15))
    msg, _, _ = app_mod.save_voice_run("gradiovoice", ref_clip, "سلام", "Urdu", False, True)
    assert engine.voice_meta("gradiovoice")["consent"] is True
    labels = [getattr(i, "kw", {}).get("label", "") for ev in events_ for i in ev.inputs]
    assert labels.count(app_mod.CONSENT_LABEL) == 2                                 # voice save + dataset prepare
    (tmp_path / "b.txt").write_text("forbidden words\n")
    monkeypatch.setenv("VOICE_CLONER_BLOCKED_PHRASES", str(tmp_path / "b.txt"))
    with pytest.raises(GuardrailError):
        app_mod.studio_run("gradiovoice", None, "", "some FORBIDDEN words", "Urdu", engine.BASE_ONLY, "Draft — fastest", False, 1.0, 1.0)
    with pytest.raises(GuardrailError): list(app_mod.live_run("gradiovoice", None, "", "forbidden words", "Urdu", engine.BASE_ONLY, False, True))
    with pytest.raises(GuardrailError): app_mod.compare_run("gradiovoice", None, "", "forbidden words", "Urdu", "x", False)


# ═════════ M5 Host check with a key ═════════
def test_host_is_checked_in_key_mode_too(monkeypatch):
    c = keyed(monkeypatch)
    assert c.get("/api/voices", headers={**K, "Host": "evil.example.com"}).status_code == 403
    assert c.get("/api/voices", headers={**K, "Host": "127.0.0.1:8000"}).status_code == 200
    c = keyed(monkeypatch, VOICE_CLONER_ALLOWED_HOSTS="abc-def.trycloudflare.com")
    assert c.get("/api/voices", headers={**K, "Host": "abc-def.trycloudflare.com"}).status_code == 200


def _cli(monkeypatch, argv, **env):
    from voice_cloner import __main__ as cli, launch
    seen = {}
    fake = types.ModuleType("uvicorn"); fake.run = lambda app, **kw: seen.update(app=app, **kw)
    monkeypatch.setitem(sys.modules, "uvicorn", fake)
    for k in ("VOICE_CLONER_API_KEY", "VOICE_CLONER_UI", "VOICE_CLONER_CORS", "VOICE_CLONER_ALLOWED_HOSTS"):
        monkeypatch.setenv(k, "x"); monkeypatch.delenv(k)
    for k, v in env.items(): monkeypatch.setenv(k, v)
    cli.main(argv)
    return seen


def test_up_allows_its_tunnel_host_trusts_its_proxy_and_prints_a_pair_link(engine, monkeypatch, capsys):
    from voice_cloner import launch
    class P:
        def terminate(self): pass
    monkeypatch.setattr(launch, "start_tunnel", lambda port: (P(), "https://quiet-river-12.trycloudflare.com"))
    seen = _cli(monkeypatch, ["up", "--port", "8124"], VOICE_CLONER_API_KEY="up-key-0123456789abcdefgh")
    out = capsys.readouterr().out
    assert seen["proxy_headers"] is True and seen["forwarded_allow_ips"] == "127.0.0.1"
    assert "quiet-river-12.trycloudflare.com" in os.environ["VOICE_CLONER_ALLOWED_HOSTS"]
    assert f"{HOSTED}/#api=https%3A%2F%2Fquiet-river-12.trycloudflare.com&pair=" in out and "up-key-0123456789abcdefgh" in out
    link = [l for l in out.split() if "pair=" in l][0]
    assert "up-key" not in link
    c = TestClient(seen["app"])
    assert c.get("/api/voices", headers={"X-API-Key": "up-key-0123456789abcdefgh", "Host": "quiet-river-12.trycloudflare.com"}).status_code == 200
    assert c.get("/api/voices", headers={"X-API-Key": "up-key-0123456789abcdefgh", "Host": "evil.example"}).status_code == 403
    r = c.post("/api/pair", json={"code": link.rsplit("pair=", 1)[1]}, headers={"Origin": HOSTED})
    assert r.status_code == 200 and r.json() == {"key": "up-key-0123456789abcdefgh"}
    assert r.headers["access-control-allow-origin"] == HOSTED


# ═════════ L6 exp parsing ═════════
@pytest.mark.parametrize("exp", ["1e5", "-1", "9" * 13, "١٢٣", " 12", "0x10", ""])
def test_malformed_exp_is_401_not_500(monkeypatch, exp):
    c = keyed(monkeypatch)
    r = c.get(f"/api/voices?sig=abc&exp={exp}")
    assert r.status_code == 401


# ═════════ L7 candidates ═════════
def test_candidate_add_needs_consent_and_apply_records_it(plain, engine):
    r = plain.post("/api/voices/auditvoice/candidates", data={"language": "Urdu", "text": "کلپ"}, files={"file": ("c.wav", WAV, "audio/wav")})
    assert r.status_code == 400 and "consent" in r.json()["detail"]
    r = plain.post("/api/voices/auditvoice/candidates", data={"language": "Urdu", "text": "کلپ", "consent": "true"}, files={"file": ("c.wav", WAV, "audio/wav")})
    cid = events(plain, r)[-1]["result"]["id"]
    meta_path = os.path.join(engine.VOICES, "auditvoice", "meta.json")
    os.remove(meta_path)
    assert plain.post(f"/api/voices/auditvoice/candidates/{cid}/apply").status_code == 200
    assert engine.voice_meta("auditvoice")["consent"] is True


# ═════════ L8 blocklist normalisation ═════════
def test_blocklist_normalisation(engine, monkeypatch, tmp_path):
    from voice_cloner import guardrails as G
    (tmp_path / "b.txt").write_text("send money\nپیسے بھیجو\nكيا\n", encoding="utf-8")
    monkeypatch.setenv("VOICE_CLONER_BLOCKED_PHRASES", str(tmp_path / "b.txt"))
    for sneaky in ("SEND​ MONEY", "send-money!", "send  money", "ｓｅｎｄ ｍｏｎｅｙ", "پیسےٗ بھیجو", "پَیسے، بھیجو", "کیا"):
        with pytest.raises(G.GuardrailError): G.ensure_allowed(sneaky)
    G.ensure_allowed("sending moneybags is fine")                       # word-boundary-free substring, but no match here
    G.ensure_allowed("a normal sentence")


def test_blocklist_checks_text_after_pronunciation_rules(plain, engine, monkeypatch, tmp_path):
    (tmp_path / "b.txt").write_text("forbidden phrase\n", encoding="utf-8")
    old = engine.pron_to_text(engine.load_pron())
    try:
        engine.save_pron("harmless = forbidden phrase")
        monkeypatch.setenv("VOICE_CLONER_BLOCKED_PHRASES", str(tmp_path / "b.txt"))
        r = plain.post("/api/generate", json={"voice": "auditvoice", "language": "English", "text": "say harmless now", "quality": "Draft"})
        assert r.status_code == 400 and "blocked" in r.json()["detail"]
    finally:
        engine.save_pron(old)


def test_live_speak_checks_what_was_heard(plain, engine, monkeypatch, tmp_path):
    (tmp_path / "b.txt").write_text("forbidden phrase\n", encoding="utf-8")
    monkeypatch.setenv("VOICE_CLONER_BLOCKED_PHRASES", str(tmp_path / "b.txt"))
    monkeypatch.setattr(engine, "get_asr", lambda: object())
    monkeypatch.setattr(engine, "transcribe_segments", lambda y, sr, lang=None, task="transcribe", vad=True:
                        ([(0.0, 1.0, "please say the Forbidden, phrase", -0.1, 0.0)], "en"))
    synth = []
    monkeypatch.setattr(engine, "_stream_text", lambda *a, **k: synth.append(1) or iter([]))
    r = plain.post("/api/live/speak", data={"voice": "auditvoice", "in_lang": "English"}, files={"file": ("a.wav", WAV, "audio/wav")})
    ev = events(plain, r)
    assert ev[-1]["type"] == "error" and "blocked" in ev[-1]["message"] and not synth
    assert not any(e["type"] == "audio" for e in ev)


# ═════════ L9 signed query ═════════
def test_signature_covers_the_query_except_after(monkeypatch, engine):
    c = keyed(monkeypatch)
    jid = c.post("/api/selftest", headers=K).json()["job_id"]
    u = c.post("/api/sign", json={"path": f"/api/jobs/{jid}/events?session=abc"}, headers=K).json()["url"]
    assert u.startswith(f"/api/jobs/{jid}/events?session=abc&sig=")
    assert c.get(u).status_code == 200
    assert c.get(u + "&after=3").status_code == 200                       # EventSource reconnect: `after` is not signed
    assert c.get(u.replace("session=abc", "session=other")).status_code == 401
    assert c.get(u + "&format=mp3").status_code == 401                    # nothing else can be added
    exp_url = c.post("/api/sign", json={"path": "/api/voices?b=2&a=1"}, headers=K).json()["url"]
    q = exp_url.split("?", 1)[1].split("&")
    reordered = "/api/voices?" + "&".join([q[1], q[0]] + q[2:])           # parameter order does not matter
    assert c.get(reordered).status_code == 200


# ═════════ info items ═════════
def test_docs_and_openapi_are_off(monkeypatch):
    c = keyed(monkeypatch)
    for p in ("/docs", "/redoc", "/openapi.json"): assert c.get(p).status_code == 404


def test_keyless_refuses_cross_site_no_cors_loads(monkeypatch):
    c = keyless(monkeypatch)
    assert c.get("/api/voices", headers=XSITE).status_code == 403
    assert c.get("/api/voices", headers={**XSITE, "Origin": "http://localhost:3000"}).status_code == 200
    assert c.get("/api/voices", headers={"Sec-Fetch-Site": "same-site"}).status_code == 200


def test_percent_encoded_secret_names_are_scrubbed():
    from voice_cloner import launch
    line = launch.scrub(f"GET /api/x?%6Bey={KEY}&s%69g=abc&exp=1&pair=code123 HTTP/1.1")
    assert KEY not in line and "abc" not in line and "code123" not in line and "exp=1" in line


def test_ffmpeg_txxx_comment_is_replaced():
    from voice_cloner import disclosure as D
    txxx = b"\x03comment\x00user text"
    tag = b"TXXX" + D._syncsafe(len(txxx)) + b"\x00\x00" + txxx
    old = b"ID3\x04\x00\x00" + D._syncsafe(len(tag)) + tag
    out = D.tag_mp3_bytes(old + b"\xff\xfb" + b"\x00" * 50, "Ali")
    assert b"TXXX" not in out and D.read_id3(out)["COMM"].endswith("(voice: Ali)")
    other = b"\x03mood\x00calm"
    keep = b"ID3\x04\x00\x00" + D._syncsafe(10 + len(other)) + b"TXXX" + D._syncsafe(len(other)) + b"\x00\x00" + other
    assert b"mood" in D.tag_mp3_bytes(keep + b"\xff\xfb", "x")


def test_rate_and_failure_tables_are_pruned(monkeypatch):
    from voice_cloner import api
    c = keyed(monkeypatch)
    t = c.app.state.guard_tables
    real = time.time
    for i in range(50):
        cl = TestClient(c.app, client=(f"10.9.{i}.1", 1))
        cl.get("/api/voices", headers={"X-API-Key": "w"}); cl.post("/api/train/stop", headers=K)
    assert len(t["fails"]) >= 50 and len(t["hits"]) >= 50
    monkeypatch.setattr(api.time, "time", lambda: real() + 3600)
    assert c.get("/api/voices", headers=K).status_code == 200            # the next request prunes idle entries
    assert len(t["fails"]) == 0 and len(t["hits"]) == 0 and len(t["locked"]) == 0


# ═════════ P one-time pairing codes ═════════
def test_pairing_code_flow(monkeypatch, caplog):
    from voice_cloner import api
    c = keyed(monkeypatch, client=("10.8.0.1", 1))
    code = api.new_pair_code()
    with caplog.at_level(logging.INFO):
        r = c.post("/api/pair", json={"code": code}, headers={"Origin": HOSTED})
    assert r.status_code == 200 and r.json() == {"key": KEY} and r.headers["access-control-allow-origin"] == HOSTED
    assert r.headers["cache-control"] == "no-store" and code not in caplog.text and KEY not in caplog.text
    again = c.post("/api/pair", json={"code": code})
    assert again.status_code == 410 and "already used" in again.json()["detail"]
    assert c.post("/api/pair", json={"code": "made-up"}).status_code == 401
    assert c.post("/api/pair", json={}).status_code == 422
    pre = c.options("/api/pair", headers={"Origin": HOSTED, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert pre.headers["access-control-allow-origin"] == HOSTED


def test_pairing_codes_expire(monkeypatch):
    from voice_cloner import api
    c = keyed(monkeypatch, client=("10.8.0.2", 1))
    code = api.new_pair_code(ttl=-1)
    assert c.post("/api/pair", json={"code": code}).status_code == 401


def test_bad_pairing_codes_count_towards_lockout_and_are_rate_limited(monkeypatch):
    from voice_cloner import api
    c = keyed(monkeypatch, client=("10.8.0.3", 1))
    for i in range(10): assert c.post("/api/pair", json={"code": f"guess{i}"}).status_code == 401
    assert c.post("/api/pair", json={"code": "guess"}).status_code == 429             # rate limit (10 / minute) or lockout
    assert c.get("/api/voices", headers={"X-API-Key": "w"}).status_code == 429        # locked for wrong keys too
    good = api.new_pair_code()
    d = keyed(monkeypatch, client=("10.8.0.4", 1))
    for i in range(9): d.post("/api/pair", json={"code": f"x{i}"})
    d.get("/api/voices", headers={"X-API-Key": "w"})                                    # 10th failure → locked
    assert d.post("/api/pair", json={"code": good}).json() == {"key": KEY}             # a valid code still works while locked


def test_pair_new_needs_the_key_and_returns_a_link(monkeypatch):
    c = keyed(monkeypatch, client=("10.8.0.5", 1))
    assert c.post("/api/pair/new").status_code == 401
    r = c.post("/api/pair/new", headers={**K, "Host": "127.0.0.1:8000"}).json()
    assert r["expires_in"] == 600 and len(r["code"]) >= 16
    assert r["link"] == f"{HOSTED}/#api=http%3A%2F%2F127.0.0.1%3A8000&pair={r['code']}"
    assert c.post("/api/pair", json={"code": r["code"]}).json() == {"key": KEY}
    assert c.post("/api/sign", json={"path": "/api/pair"}, headers=K).status_code == 400


def test_pair_in_keyless_mode(monkeypatch):
    c = keyless(monkeypatch)
    assert c.post("/api/pair", json={"code": "x"}).status_code == 409
