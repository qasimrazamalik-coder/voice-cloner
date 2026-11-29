"""Cloning-quality tooling: text prep, heard-text, split retry, the fixed evaluation set, reference candidates."""
import pytest


@pytest.mark.parametrize("text,lang,expected", [
    ("ملاقات 3:30 بجے، اور 9:00 بجے۔", "ur", "ملاقات 3 بج کر 30 منٹ، اور 9 بجے۔"),
    ("at 4:05 and 4:45", "en", "at 4 oh 5 and 4 45"),
    ("Rs. 5,000 اور Rs 20", "ur", "5,000 روپے اور 20 روپے"),
    ("$20", "en", "20 dollars"),
    ("Dr. Ali met Mr. Khan", "en", "Doctor Ali met Mister Khan"),
    ("15/03/2026", "ur", "15 مارچ 2026"),
    ("05-11-26", "en", "5 November 2026"),
    ("31/13/2026", "en", "31/13/2026"),          # month 13: not a date, left alone
])
def test_expand_symbols(engine, text, lang, expected):
    assert engine.expand_symbols(text, lang) == expected


def test_prepare_text_speaks_numbers_after_expansion(engine):
    out = engine.prepare_text("فیس Rs. 5,000 ہے، ملاقات 15/03/2026", "ur", {})
    assert "5,000" not in out and "2026" not in out and "روپے" in out and "مارچ" in out
    en = engine.prepare_text("Dr. Ali paid $20", "en", {})
    assert en.startswith("Doctor Ali paid") and en.endswith("dollars")       # digits spoken only when num2words is installed


def test_split_point_prefers_the_comma_near_the_middle(engine):
    s = "وہ ڈاکٹر کے پاس گیا، مگر دوا لینا بھول گیا بالکل"
    cut = engine.split_point(s)
    assert s[:cut].rstrip().endswith("،") and s[cut:].strip().startswith("مگر")
    assert engine.split_point("too short to split") is None
    no_comma = "one two three four five six seven eight"
    cut = engine.split_point(no_comma)
    assert no_comma[cut] == " " and 10 < cut < len(no_comma) - 10


def test_heard_text_is_kept_per_part(engine, ref_clip, monkeypatch):
    def judge(wav, spoken, lang, ref_emb):
        engine.HEARD[id(wav)] = (wav, "سنا ہوا متن")
        return engine.take_score(0.9, 0.01), 0.9, 0.01
    monkeypatch.setattr(engine, "judge", judge)
    engine.studio_generate(engine.UPLOAD, ref_clip, "", "ایک جملہ۔", "Urdu", engine.BASE_ONLY, "Draft — fast preview", True, 1.0, 1.0)
    assert engine.S["chunks"][0]["heard"] == "سنا ہوا متن"


def test_split_retry_is_used_only_if_it_scores_better(engine, ref_clip, fake_model, monkeypatch):
    long = "یہ ایک بہت لمبا جملہ ہے، جس میں بہت سے الفاظ ہیں اور یہ بار بار ناکام ہوتا ہے۔"
    # whole sentence always 🔴; the joined halves (judged against the full text) are 🟢
    calls = {"n": 0}
    def judge2(wav, spoken, lang, ref_emb):
        calls["n"] += 1
        joined = spoken == long and calls["n"] > 8        # after 3 + 5 whole-sentence takes
        sim, err = (0.9, 0.01) if joined else (0.5, 0.4)
        engine.HEARD[id(wav)] = (wav, "heard")
        return engine.take_score(sim, err), sim, err
    monkeypatch.setattr(engine, "judge", judge2)
    v = engine.build_voice(engine.get_tts(engine.BASE_ONLY), ref_clip, "x", None)
    wav, sim, err = engine.take_with_escalation(long, v, "ur", 32, 1.0, 3, None)
    assert engine.badge(sim, err) == "🟢" and engine.pop_heard() == "heard"
    # a sentence too short to split just keeps its best take
    calls["n"] = 100
    wav, sim, err = engine.take_with_escalation("چھوٹا جملہ", v, "ur", 32, 1.0, 3, None)
    assert engine.badge(sim, err) == "🔴"


def _stub_judge(engine, monkeypatch, sim=0.9, err=0.02):
    def judge(wav, spoken, lang, ref_emb):
        engine.HEARD[id(wav)] = (wav, spoken)
        return engine.take_score(sim, err), sim, err
    monkeypatch.setattr(engine, "judge", judge)


@pytest.fixture
def saved_voice(engine, ref_clip):
    engine.save_voice("qualvoice", ref_clip, "میرا نام علی ہے۔", "Urdu", True)
    return "qualvoice"


def test_eval_run_is_saved_and_listed(engine, saved_voice, monkeypatch):
    from voice_cloner import evalset as EV
    _stub_judge(engine, monkeypatch)
    rec = EV.run_eval(saved_voice, "Urdu", label="baseline", limit=4)
    assert rec["summary"]["sentences"] == 4 and rec["summary"]["green"] == 4 and rec["judges"] is True
    assert rec["rows"][2]["spoken"].startswith("کل صبح") and "8" not in rec["rows"][2]["spoken"].split("بجے")[0].replace("آٹھ", "")
    assert EV.load_eval(rec["id"])["summary"] == rec["summary"]
    assert rec["id"] in [r["id"] for r in EV.list_evals()]
    with pytest.raises(ValueError): EV.load_eval("../etc/passwd")


def test_eval_without_judges_says_so(engine, saved_voice):
    from voice_cloner import evalset as EV
    rec = EV.run_eval(saved_voice, "English", label="nojudge", limit=2)
    assert rec["judges"] is False and rec["summary"]["unscored"] == 2 and rec["summary"]["mean_sim"] is None
    cmp = EV.compare_evals(rec["id"], rec["id"])
    assert "unscored" in cmp["verdict"]


def test_compare_picks_the_better_run(engine, saved_voice, monkeypatch):
    from voice_cloner import evalset as EV
    _stub_judge(engine, monkeypatch, 0.70, 0.20); a = EV.run_eval(saved_voice, "Urdu", label="worse", limit=3)
    _stub_judge(engine, monkeypatch, 0.90, 0.02); b = EV.run_eval(saved_voice, "Urdu", label="better", limit=3)
    c = EV.compare_evals(a["id"], b["id"])
    assert c["verdict"] == "B is better" and c["delta"]["mean_err"] < 0 and c["delta"]["mean_sim"] > 0
    assert EV.compare_evals(b["id"], a["id"])["verdict"] == "A is better"
    en = EV.run_eval(saved_voice, "English", label="en", limit=2)
    with pytest.raises(ValueError, match="different languages"): EV.compare_evals(a["id"], en["id"])


def test_candidates_rank_and_apply(engine, saved_voice, ref_clip, monkeypatch):
    from voice_cloner import evalset as EV
    with pytest.raises(ValueError, match="at least one"): EV.score_candidates(saved_voice)
    cid = EV.add_candidate(saved_voice, ref_clip, "دوسرا کلپ۔", "Urdu")
    assert EV.list_candidates(saved_voice) == [cid]
    _stub_judge(engine, monkeypatch)
    res = EV.score_candidates(saved_voice, "Urdu", 3)
    assert {r["id"] for r in res["ranking"]} == {"current", cid} and res["judged"] and res["best"]
    msg = EV.apply_candidate(saved_voice, cid)
    assert "now the reference" in msg
    assert len(EV.list_candidates(saved_voice)) == 2                      # the old reference is kept → undoable
    assert open(f"{engine.VOICES}/{saved_voice}/ref.txt", encoding="utf-8").read().strip() == "دوسرا کلپ۔"
    with pytest.raises(ValueError): EV.apply_candidate(saved_voice, "nope")
