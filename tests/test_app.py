"""The web app builds, and every button/dropdown is wired to a handler with the right number of inputs."""
import inspect
import os


def test_app_builds_and_launches(built_app):
    app_mod, blocks, events = built_app
    assert len(events) >= 25
    assert app_mod.launch(share=True)["share"] is True


def test_every_handler_accepts_its_inputs(built_app):
    _, _, events = built_app
    problems = []
    for ev in events:
        try:
            sig = inspect.signature(ev.fn)
        except (TypeError, ValueError):
            continue
        params = [p for p in sig.parameters.values() if p.name != "progress"]
        if any(p.kind == p.VAR_POSITIONAL for p in params):
            continue
        required = [p for p in params if p.default is p.empty]
        if not (len(required) <= len(ev.inputs) <= len(params)):
            problems.append(f"{getattr(ev.fn, '__name__', ev.fn)}: {len(ev.inputs)} inputs vs {len(params)} params")
    assert not problems, problems


def test_errors_become_toasts_not_crashes(built_app, engine):
    import gradio as gr
    app_mod, _, _ = built_app
    run = app_mod.safe(app_mod.studio_run, 5)
    out = run(engine.UPLOAD, None, "", "", "Urdu", engine.BASE_ONLY, "Final — best quality", True, 1.0, 1.0)
    assert len(out) == 5 and any("script" in w for w in gr.WARNINGS)


def test_cli_model_flag(engine):
    import pytest
    from voice_cloner.__main__ import _model
    assert _model(None) == engine.AUTO
    assert "Urdu fine-tune" in _model("urdu fine-tune") and _model("org/custom") == "org/custom"
    with pytest.raises(SystemExit): _model("nonsense")


def test_cli_parses(engine):
    from voice_cloner.__main__ import _quality
    assert _quality("draft").startswith("Draft") and _quality("Max").startswith("Max")


def test_cli_api_subcommand_wires_uvicorn(engine, monkeypatch):
    import sys, types
    from voice_cloner import __main__ as cli
    seen = {}
    fake = types.ModuleType("uvicorn"); fake.run = lambda app, **kw: seen.update(app=app, **kw)
    monkeypatch.setitem(sys.modules, "uvicorn", fake)
    monkeypatch.setenv("VOICE_CLONER_API_KEY", "x" * 30); monkeypatch.delenv("VOICE_CLONER_API_KEY")   # restored (unset) afterwards
    key_file = os.path.join(engine.HOME, ".api_key")
    try:
        cli.main(["api", "--port", "8123"])
        assert seen["port"] == 8123 and seen["host"] == "127.0.0.1" and seen["app"].title == "Voice Cloner API"
        assert os.environ["VOICE_CLONER_API_KEY"] == open(key_file).read().strip()      # the API runs with the saved pairing key
    finally:
        if os.path.exists(key_file): os.remove(key_file)
