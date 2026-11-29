"""Command line.

    python -m voice_cloner app   [--home DIR] [--share] [--port 7860]
    python -m voice_cloner api   [--host 127.0.0.1] [--port 8000]      (backend for the Next.js studio in web/)
    python -m voice_cloner say   --voice NAME --text "..." [--lang ur|en] [--out out.wav]
    python -m voice_cloner say   --ref clip.wav --file script.txt --quality Draft
    python -m voice_cloner say   --voice NAME --text "..." --model "Urdu fine-tune" [--no-fallback]
    python -m voice_cloner selftest
"""
import argparse, json, os, shutil, sys


def _quality(name):
    from .engine import QUALITY
    for q in QUALITY:
        if q.lower().startswith(name.lower()): return q
    raise SystemExit(f"--quality must be one of: {', '.join(q.split(' ')[0] for q in QUALITY)}")


def _model(name):
    from .engine import MODELS, AUTO
    if not name: return AUTO
    hits = [k for k in MODELS if name.lower() in k.lower()]
    if len(hits) == 1: return hits[0]
    if "/" in name or os.path.exists(name): return name          # a Hugging Face id or a local checkpoint
    raise SystemExit(f"--model must match one of: {'; '.join(MODELS)} (or be a Hugging Face id / local path)")


def main(argv=None):
    p = argparse.ArgumentParser(prog="voice-cloner", description="Urdu + English voice cloning (OmniVoice)")
    p.add_argument("--home", help="storage folder for voices / adapters / history (default ~/VoiceCloner or $VOICE_CLONER_HOME)")
    p.add_argument("--work-dir", help="folder for large temporary training files")
    sub = p.add_subparsers(dest="cmd")

    a = sub.add_parser("app", help="start the web app")
    a.add_argument("--share", action="store_true", help="create a public gradio.live link")
    a.add_argument("--host", default=None, help="e.g. 0.0.0.0 to allow other devices on your network")
    a.add_argument("--port", type=int, default=None)

    b = sub.add_parser("api", help="start the HTTP API (FastAPI) used by the Next.js studio")
    b.add_argument("--host", default="127.0.0.1", help="keep 127.0.0.1: the API has no login")
    b.add_argument("--port", type=int, default=8000)

    s = sub.add_parser("say", help="render a script to an audio file")
    who = s.add_mutually_exclusive_group(required=True)
    who.add_argument("--voice", help="name of a saved voice")
    who.add_argument("--ref", help="path to a reference clip")
    what = s.add_mutually_exclusive_group(required=True)
    what.add_argument("--text"); what.add_argument("--file", help="UTF-8 text file with the script")
    s.add_argument("--ref-text", default="", help="exact words spoken in --ref (optional)")
    s.add_argument("--lang", choices=["ur", "en"], default="ur")
    s.add_argument("--adapter", default=None, help="name of a trained adapter")
    s.add_argument("--quality", default="Final", help="Draft | Final | Max")
    s.add_argument("--speed", type=float, default=1.0)
    s.add_argument("--model", default=None, help="speech model: part of a registered name, a Hugging Face id or a local path (default: auto)")
    s.add_argument("--no-fallback", action="store_true", help="do not retry weak parts or fall back to other models")
    s.add_argument("--out", default="voice_cloner_output.wav")

    ev = sub.add_parser("eval", help="render a fixed sentence set and score it (voice match, word error, time); or compare two runs")
    ev.add_argument("--voice", help="name of a saved voice")
    ev.add_argument("--lang", choices=["ur", "en"], default="ur")
    ev.add_argument("--adapter", default=None); ev.add_argument("--model", default=None)
    ev.add_argument("--quality", default="Final"); ev.add_argument("--label", default="")
    ev.add_argument("--no-fallback", action="store_true"); ev.add_argument("--limit", type=int, default=None, help="only the first N sentences")
    ev.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"), help="compare two saved runs instead of rendering")

    sub.add_parser("selftest", help="check GPU, models and accuracy end to end")
    args = p.parse_args(argv)

    from . import engine
    engine.configure(args.home, args.work_dir)

    if args.cmd in (None, "app"):
        from .app import launch
        launch(share=getattr(args, "share", False), server_name=getattr(args, "host", None), server_port=getattr(args, "port", None))
    elif args.cmd == "api":
        try: import uvicorn
        except ImportError: raise SystemExit("The API needs extra packages: pip install -r requirements-api.txt")
        from .api import app
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    elif args.cmd == "say":
        text = args.text if args.text is not None else open(args.file, encoding="utf-8").read()
        language = {v: k for k, v in engine.LANG.items()}[args.lang]
        wav, files, report, _ = engine.studio_generate(
            args.voice or engine.UPLOAD, args.ref, args.ref_text, text, language,
            args.adapter or engine.BASE_ONLY, _quality(args.quality), True, args.speed, 1.0,
            _model(args.model), not args.no_fallback,
            progress=lambda frac, desc="": print(f"  {desc}", file=sys.stderr))
        shutil.copy(wav, args.out)
        for f in files: shutil.copy(f, os.path.splitext(args.out)[0] + os.path.splitext(f)[1])
        print(report); print(f"\n✅ saved {args.out}")
    elif args.cmd == "eval":
        from . import evalset
        if args.compare: print(evalset.compare_evals(*args.compare)["markdown"]); return
        if not args.voice: raise SystemExit("eval needs --voice NAME (or --compare RUN_A RUN_B)")
        language = {v: k for k, v in engine.LANG.items()}[args.lang]
        rec = evalset.run_eval(args.voice, language, args.adapter or engine.BASE_ONLY, _model(args.model), _quality(args.quality),
                               not args.no_fallback, args.label, args.limit, progress=lambda frac, desc="": print(f"  {desc}", file=sys.stderr))
        print(json.dumps(rec["summary"], ensure_ascii=False, indent=1)); print(f"\n✅ saved run {rec['id']}")
        if not rec["judges"]: print("⚠ no judge was available — scores are empty; install faster-whisper and transformers to measure.")
    elif args.cmd == "selftest":
        print(engine.self_test().replace("\n\n", "\n"))


if __name__ == "__main__":
    main()
