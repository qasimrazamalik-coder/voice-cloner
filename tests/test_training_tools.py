"""Fine-tuning helpers: clip flags, recording-level held-out split, adapter management, training estimate."""
import json, os, zipfile
import pytest


def clip(i, src, **kw):
    e = {"id": f"c{i}", "audio_path": f"/x/{i}.wav", "text": "ایک دو تین چار پانچ چھ سات", "language_id": "ur", "dur": 5.0, "lp": -0.2, "src": src,
         "peak": 0.8, "quiet": 0.1}
    e.update(kw); return e


def test_clip_flags(engine):
    assert engine.clip_flags(clip(0, "a")) == []
    assert "low_confidence" in engine.clip_flags(clip(0, "a", lp=-1.2))
    assert "too_short" in engine.clip_flags(clip(0, "a", dur=1.0, text="ہاں"))
    assert "too_long" in engine.clip_flags(clip(0, "a", dur=15.0))
    assert "clipping" in engine.clip_flags(clip(0, "a", peak=1.0))
    assert "silence" in engine.clip_flags(clip(0, "a", quiet=0.6))
    assert "fast_text" in engine.clip_flags(clip(0, "a", dur=2.0, text="ا" * 80))
    assert "slow_text" in engine.clip_flags(clip(0, "a", dur=10.0, text="ہاں ہاں"))
    assert engine.clip_flags({"dur": 5, "text": "ٹھیک ہے ٹھیک ہے ٹھیک ہے"}) == []           # old datasets without lp/peak/quiet: no false alarms


def test_clip_stats(engine):
    import numpy as np
    loud = np.ones(24000, dtype=np.float32)
    assert engine.clip_stats(loud, 24000) == {"peak": 1.0, "quiet": 0.0}
    mixed = np.concatenate([np.zeros(24000), 0.5 * np.ones(24000)]).astype(np.float32)
    st = engine.clip_stats(mixed, 24000)
    assert st["peak"] == 0.5 and 0.45 < st["quiet"] < 0.55
    assert engine.clip_stats(np.zeros(0), 24000)["quiet"] == 1.0


def test_split_holds_out_whole_recordings(engine):
    name = "splittest"; os.makedirs(engine.ds_dir(name), exist_ok=True)
    entries = [clip(i, f"rec{i % 6}.wav") for i in range(60)]
    ntr, ndv = engine.write_splits(name, entries)
    read = lambda s: [json.loads(l)["id"] for l in open(f"{engine.ds_dir(name)}/{s}.jsonl", encoding="utf-8")]
    by_id = {e["id"]: e["src"] for e in entries}
    dev_src = {by_id[i] for i in read("dev")}; train_src = {by_id[i] for i in read("train")}
    assert ndv == len(read("dev")) >= 2 and ntr == len(read("train")) and ntr + ndv == 60
    assert dev_src and train_src and not (dev_src & train_src)                      # no recording on both sides


def test_split_falls_back_to_random_without_enough_recordings(engine):
    name = "splitrand"; os.makedirs(engine.ds_dir(name), exist_ok=True)
    entries = [clip(i, "only.wav") for i in range(40)]
    ntr, ndv = engine.write_splits(name, entries)
    assert (ntr, ndv) == (38, 2)
    legacy = [{k: v for k, v in clip(i, "x").items() if k != "src"} for i in range(40)]      # datasets made before `src` existed
    assert sum(engine.write_splits(name, legacy)) == 40


def test_dataset_flags_report(engine):
    name = "flagrep"; os.makedirs(engine.ds_dir(name), exist_ok=True)
    engine.save_entries(name, [clip(0, "a"), clip(1, "a", lp=-1.5, peak=1.0), clip(2, "b", dur=0.8, text="ہاں")])
    rep = engine.dataset_flags(name)
    assert rep["total"] == 3 and rep["flagged"] == 2
    assert rep["clips"][0]["id"] == "c1" and len(rep["clips"][0]["reasons"]) == 2         # most-flagged first, with readable reasons


@pytest.fixture
def adapter(engine):
    d = f"{engine.ADAPTERS}/myad/final"; os.makedirs(d, exist_ok=True)
    open(f"{d}/adapter_config.json", "w").write("{}"); open(f"{d}/adapter_model.safetensors", "wb").write(b"x" * 2048)
    os.makedirs(f"{engine.RUNS}/myad", exist_ok=True)
    json.dump({"steps_done": 900, "sec_per_step": 1.5, "data_minutes": 22.0}, open(f"{engine.RUNS}/myad/train_meta.json", "w"))
    ck = f"{engine.RUNS}/myad/exp/checkpoint-900"; os.makedirs(ck, exist_ok=True)
    open(f"{ck}/adapter_config.json", "w").write("{}"); open(f"{ck}/adapter_model.safetensors", "wb").write(b"y")
    engine.export_adapter("myad", ck)
    return "myad"


def test_adapter_metadata_zip_and_delete(engine, adapter):
    info = engine.adapter_info(adapter)
    assert info["base_model"] == engine.MODEL_ID and info["training"]["sec_per_step"] == 1.5 and info["size_mb"] >= 0
    z = engine.export_adapter_zip(adapter)
    with zipfile.ZipFile(z) as zf: assert "myad/adapter_config.json" in zf.namelist() and "myad/source.json" in zf.namelist()
    assert adapter in engine.list_adapters()
    assert "Deleted" in engine.delete_adapter(adapter) and adapter not in engine.list_adapters()
    for bad in ("nope", engine.BASE_ONLY):
        with pytest.raises(ValueError): engine.delete_adapter(bad)
    with pytest.raises(ValueError): engine.adapter_info("nope")


def test_estimate_uses_only_measured_speed(engine, adapter):
    name = "esttest"; os.makedirs(engine.ds_dir(name), exist_ok=True)
    engine.save_entries(name, [clip(i, f"r{i % 4}") for i in range(10)])               # 50 s of speech
    est = engine.training_estimate(name, 600)
    assert est["sec_per_step"] == 1.5 and est["eta_minutes"] == 15.0 and "last training run" in est["eta_note"]
    assert any("under ~10 min" in w for w in est["warnings"])
    for p in (f"{engine.RUNS}/myad/train_meta.json",): os.remove(p)
    est = engine.training_estimate(name, 600)
    assert est["eta_minutes"] is None and "no earlier run" in est["eta_note"]           # nothing measured → nothing invented
    assert engine.training_estimate("ghost", 100)["warnings"] == ["No dataset with that name yet."]


def test_http_routes(engine, adapter):
    from fastapi.testclient import TestClient
    from voice_cloner import api
    c = TestClient(api.create_app())
    assert c.get("/api/adapters/myad").json()["name"] == "myad"
    assert c.get("/api/adapters/myad/zip").headers["content-type"] == "application/zip"
    assert c.get("/api/adapters/zzz").status_code == 404 and c.delete("/api/adapters/zzz").status_code == 404
    assert "warnings" in c.get("/api/train/estimate", params={"name": "myad", "steps": 100}).json()
    assert c.get("/api/datasets/flagrep/flags").json()["flagged"] == 2
    assert c.delete("/api/adapters/myad").json()["adapters"] == [engine.BASE_ONLY]


def _fake_run(engine, monkeypatch, losses):
    stopped = []
    monkeypatch.setattr(engine, "tokenize_if_needed", lambda name: iter(()))
    monkeypatch.setattr(engine, "stop_training", lambda: stopped.append(1) or "stopped")
    def stream(cmd, env=None):
        for i, v in enumerate(losses, 1):
            yield f"Step {i * 100} train/loss: 1.0"
            yield f"Eval Loss: {v}"
    monkeypatch.setattr(engine, "_run_stream", stream)
    return stopped


def _train(engine, name, patience):
    return list(engine.train_voice(name, 1000, 32, 64, 0.05, "Attention only", 1e-4, 4096, 2, 0.02, 100, False, patience))


def test_early_stop_after_patience(engine, monkeypatch):
    name = "earlystop"; os.makedirs(engine.ds_dir(name), exist_ok=True)
    engine.save_entries(name, [clip(i, f"r{i % 4}") for i in range(10)])
    stopped = _fake_run(engine, monkeypatch, [2.0, 1.5, 1.6, 1.7, 1.8])      # best at check 2, then three checks without improvement
    out = _train(engine, name, patience=3)
    assert len(stopped) == 1 and "stopping early" in out[-1][0] and "finished early" in out[-1][0]
    meta = json.load(open(f"{engine.RUNS}/{name}/train_meta.json"))
    assert meta["stopped_early"] is True and meta["best_test_loss"] == 1.5 and meta["steps_done"] >= 300


def test_no_early_stop_by_default(engine, monkeypatch):
    name = "noearly"; os.makedirs(engine.ds_dir(name), exist_ok=True)
    engine.save_entries(name, [clip(i, f"r{i % 4}") for i in range(10)])
    stopped = _fake_run(engine, monkeypatch, [2.0, 2.1, 2.2, 2.3, 2.4])
    _train(engine, name, patience=0)
    assert stopped == [] and json.load(open(f"{engine.RUNS}/{name}/train_meta.json"))["stopped_early"] is False
