"""Model selection, load-failure fallback, and weak-part escalation / fallback models."""
import pytest

BASE, URDU_FT = "k2-fsa/OmniVoice", "mlwithabdullah/omnivoice-urdu-3h"


def test_chain_auto_has_base_first_then_fallbacks(engine):
    assert engine.model_chain(engine.AUTO, "ur", engine.BASE_ONLY, True) == [engine.MODEL_ID, URDU_FT]
    assert engine.model_chain(engine.AUTO, "ur", engine.BASE_ONLY, False) == [engine.MODEL_ID]


def test_chain_explicit_model_goes_first(engine):
    label = next(k for k in engine.MODELS if "Urdu fine-tune" in k)
    assert engine.model_chain(label, "ur", engine.BASE_ONLY, True) == [URDU_FT, engine.MODEL_ID]
    assert engine.model_chain("someone/custom-model", "en", engine.BASE_ONLY, True)[0] == "someone/custom-model"


def test_adapter_pins_the_base_model(engine):
    assert engine.model_chain(URDU_FT, "ur", "my_adapter", True) == [engine.MODEL_ID]
    with pytest.raises(ValueError, match="adapter"):
        engine.get_tts("my_adapter", model=URDU_FT)


def test_unloadable_model_is_skipped(engine, ref_clip, fake_model):
    fake_model.fail_ids = {engine.MODEL_ID}
    try:
        engine.free_models(keep_judges=True)
        engine.studio_generate(engine.UPLOAD, ref_clip, "", "ایک جملہ۔", "Urdu", engine.BASE_ONLY, "Draft — fast preview", True, 1.0, 1.0)
        assert fake_model.calls[-1]["model"] == URDU_FT
        assert engine.S["chunks"][0]["model"] == URDU_FT
    finally:
        fake_model.fail_ids = set()
        engine.free_models(keep_judges=True)


def test_no_model_loads_is_a_clear_error(engine, ref_clip, fake_model):
    fake_model.fail_ids = {engine.MODEL_ID, URDU_FT}
    try:
        engine.free_models(keep_judges=True)
        with pytest.raises(RuntimeError, match="No speech model"):
            engine.studio_generate(engine.UPLOAD, ref_clip, "", "ایک جملہ۔", "Urdu", engine.BASE_ONLY, "Draft — fast preview", True, 1.0, 1.0)
    finally:
        fake_model.fail_ids = set()
        engine.free_models(keep_judges=True)


def _fake_judge(engine, monkeypatch, bad_models):
    """Judges mark any audio made by a model in ``bad_models`` as 🔴 and everything else as 🟢."""
    def judge(wav, spoken, lang, ref_emb):
        bad = engine.M["model"] in bad_models
        sim, err = (0.50, 0.40) if bad else (0.90, 0.01)
        return engine.take_score(sim, err), sim, err
    monkeypatch.setattr(engine, "judge", judge)


def test_weak_part_is_redone_on_fallback_model(engine, ref_clip, fake_model, monkeypatch):
    engine.free_models(keep_judges=True); fake_model.calls.clear()
    _fake_judge(engine, monkeypatch, bad_models={engine.MODEL_ID})
    engine.studio_generate(engine.UPLOAD, ref_clip, "", "جملہ ایک۔", "Urdu", engine.BASE_ONLY, "Final — best quality", True, 1.0, 1.0)
    c = engine.S["chunks"][0]
    assert c["model"] == URDU_FT and engine.badge(c["sim"], c["err"]) == "🟢"
    # primary: 3 takes, then the escalation with 5 takes at +16 steps; then the fallback model
    assert [(x["n"], x["steps"], x["model"]) for x in fake_model.calls] == [(3, 32, BASE), (5, 48, BASE), (3, 32, URDU_FT)]
    assert "omnivoice-urdu-3h" in engine.report_md()


def test_fallback_off_keeps_single_model(engine, ref_clip, fake_model, monkeypatch):
    engine.free_models(keep_judges=True); fake_model.calls.clear()
    _fake_judge(engine, monkeypatch, bad_models={engine.MODEL_ID})
    engine.studio_generate(engine.UPLOAD, ref_clip, "", "جملہ ایک۔", "Urdu", engine.BASE_ONLY, "Final — best quality", True, 1.0, 1.0,
                           engine.AUTO, False)
    assert {x["model"] for x in fake_model.calls} == {BASE} and len(fake_model.calls) == 1
    assert engine.S["chunks"][0]["model"] == BASE


def test_good_parts_never_touch_fallbacks(engine, ref_clip, fake_model, monkeypatch):
    engine.free_models(keep_judges=True); fake_model.calls.clear()
    _fake_judge(engine, monkeypatch, bad_models=set())
    engine.studio_generate(engine.UPLOAD, ref_clip, "", "جملہ ایک۔", "Urdu", engine.BASE_ONLY, "Final — best quality", True, 1.0, 1.0)
    assert len(fake_model.calls) == 1 and fake_model.calls[0]["model"] == BASE


def test_fallback_result_is_kept_only_if_better(engine, ref_clip, fake_model, monkeypatch):
    engine.free_models(keep_judges=True)
    def judge(wav, spoken, lang, ref_emb):          # the fallback model is even worse
        sim, err = (0.60, 0.30) if engine.M["model"] == engine.MODEL_ID else (0.40, 0.60)
        return engine.take_score(sim, err), sim, err
    monkeypatch.setattr(engine, "judge", judge)
    engine.studio_generate(engine.UPLOAD, ref_clip, "", "جملہ ایک۔", "Urdu", engine.BASE_ONLY, "Final — best quality", True, 1.0, 1.0)
    c = engine.S["chunks"][0]
    assert c["model"] == engine.MODEL_ID and c["sim"] == 0.60


def test_retake_uses_fallback_too(engine, ref_clip, fake_model, monkeypatch):
    engine.free_models(keep_judges=True)
    _fake_judge(engine, monkeypatch, bad_models=set())
    engine.studio_generate(engine.UPLOAD, ref_clip, "", "جملہ ایک۔", "Urdu", engine.BASE_ONLY, "Final — best quality", True, 1.0, 1.0)
    _fake_judge(engine, monkeypatch, bad_models={engine.MODEL_ID})
    engine.studio_retake("1", "")
    assert engine.S["chunks"][0]["model"] == URDU_FT


def test_saved_prompt_not_reused_on_other_models(engine, ref_clip, fake_model, monkeypatch):
    engine.save_voice("cache_voice", ref_clip, "میرا نام علی ہے۔", "Urdu", True)
    loads = []
    class Spy:
        @staticmethod
        def load(path): loads.append(path); return object()
    monkeypatch.setattr(engine, "_voice_prompt_cls", lambda: Spy)
    path, txt, _, _, prompt_path = engine.resolve_reference("cache_voice", None, "", "ur", True)
    assert prompt_path                                     # a cached prompt exists on disk
    engine.free_models(keep_judges=True); engine.get_tts(model=URDU_FT)
    engine.build_voice(engine.M["tts"], path, txt, prompt_path)
    assert loads == []                                     # other model: rebuilt from the clip, cache ignored
    engine.free_models(keep_judges=True); engine.get_tts()
    engine.build_voice(engine.M["tts"], path, txt, prompt_path)
    assert loads == [prompt_path]                          # base model: cache reused
    engine.free_models(keep_judges=True)


def test_live_accepts_model(engine, ref_clip, fake_model):
    engine.free_models(keep_judges=True)
    label = next(k for k in engine.MODELS if "Urdu fine-tune" in k)
    list(engine.live_tts(engine.UPLOAD, ref_clip, "", "ایک۔", "Urdu", engine.BASE_ONLY, True, True, label))
    assert fake_model.calls[-1]["model"] == URDU_FT
    engine.free_models(keep_judges=True)
