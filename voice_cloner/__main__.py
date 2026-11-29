"""Command line.

    python -m voice_cloner app   [--home DIR] [--share] [--port 7860]
    python -m voice_cloner api   [--host 127.0.0.1] [--port 8000] [--open] [--new-key] [--no-key]   (backend for the studio; prints a connect link)
    python -m voice_cloner up    [--ui https://your-studio.vercel.app] [--port 8000] [--new-key]   (API + public tunnel + key, prints a connect link)
    python -m voice_cloner say   --voice NAME --text "..." [--lang ur|en] [--out out.wav]
    python -m voice_cloner say   --ref clip.wav --file script.txt --quality Draft
    python -m voice_cloner say   --voice NAME --text "..." --model "Urdu fine-tune" [--no-fallback]
    python -m voice_cloner selftest
    python -m voice_cloner mcp   [--transport stdio|http] [--host 127.0.0.1] [--port 8765] [--api URL]   (MCP server for Claude, Codex, Cursor, ...)
    python -m voice_cloner agent [--model NAME] [--ollama URL | --openai-url URL] [--api URL] "request"  (drive it with a local LLM)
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


def _pairing_key(launch, home, rotate=False):
    """(key, source): VOICE_CLONER_API_KEY if set, else the key saved in <home>/.api_key (created once, replaced with --new-key).
    The key is exported to VOICE_CLONER_API_KEY so the API (and anything it starts) uses it."""
    env = os.environ.get("VOICE_CLONER_API_KEY", "").strip()
    if rotate:
        _, path, _ = launch.load_or_create_key(home, rotate=True)
        print(f"  New pairing key saved in {path}. Studios and links that used the old key must reconnect.")
        if env: print("  Note: VOICE_CLONER_API_KEY is set in your environment and overrides the saved key.")
    if env: key, source = env, "the VOICE_CLONER_API_KEY environment variable"
    else:
        key, path, _ = launch.load_or_create_key(home)
        source = f"{path}  (make a new key with --new-key)"
    if len(key) < 16: raise SystemExit("VOICE_CLONER_API_KEY is too short: use at least 16 random characters (or unset it to use the saved key).")
    os.environ["VOICE_CLONER_API_KEY"] = key
    return key, source


def api_key_for(args, launch, home):
    """(key, source) `api` runs with (("", "") for --no-key). Refuses key-less mode on anything but a loopback host."""
    if args.no_key:
        if args.new_key: raise SystemExit("--no-key and --new-key cannot be used together.")
        if not launch.is_loopback(args.host):
            raise SystemExit(f"Refusing to listen on {args.host} without a key: anyone on your network could use your voices and GPU. "
                             "Drop --no-key (a pairing key is the default), or use --host 127.0.0.1.")
        os.environ.pop("VOICE_CLONER_API_KEY", None)
        return "", ""
    return _pairing_key(launch, home, args.new_key)


def print_banner(args, launch, key, source, hosted_ui, pair=""):
    """What `api` prints on start: the local address, a one-click connect link (a one-time pairing code in the #fragment,
    never the key), the key for manual entry, and a privacy warning."""
    port = args.port
    local = f"http://127.0.0.1:{port}"
    ui = os.environ.get("VOICE_CLONER_UI")
    ui = hosted_ui if ui is None else ui.strip()
    print("\n  Voice Cloner API")
    print(f"  Local address : {local}" + ("" if launch.is_loopback(args.host) else f"   (listening on {args.host}:{port})"))
    if not key:
        print("  Mode          : NO KEY (--no-key). Only this computer and the local dev studio (http://localhost:3000) can connect;")
        print("                  the hosted studio is refused in this mode. Start without --no-key to use it.\n")
        return ""
    link = ""
    if ui:
        try: link = launch.connect_link(ui, local, key, pair=pair)
        except ValueError: link = ""
    if link:
        print(f"  Connect link  : {link}")
        print("                  Open it in your browser: it connects the studio to this backend. The link works once, for 10 minutes;")
        print("                  restart the API (or use Settings → pair another device) for a new one.")
    else:
        print("  Studio        : open your studio's Settings and enter the address and key shown here.")
    print(f"  API key       : {key}")
    print(f"  Key from      : {source}")
    print("\n  Keep this key private: anyone who has it can use this backend (your voices and GPU).")
    if not launch.is_loopback(args.host):
        print(f"  Listening on {args.host}: other devices on your network can reach this port (they still need the key).")
    print("  Keep this window open; Ctrl+C stops the API.\n")
    if args.open:
        if link: launch.wait_and_open(link, args.host, port)
        else: print("  (--open: there is no studio address to open; set VOICE_CLONER_UI)")
    return link


def main(argv=None):
    p = argparse.ArgumentParser(prog="voice-cloner", description="Urdu + English voice cloning (OmniVoice)")
    p.add_argument("--home", help="storage folder for voices / adapters / history (default ~/VoiceCloner or $VOICE_CLONER_HOME)")
    p.add_argument("--work-dir", help="folder for large temporary training files")
    sub = p.add_subparsers(dest="cmd")

    a = sub.add_parser("app", help="start the web app")
    a.add_argument("--share", action="store_true", help="create a public gradio.live link")
    a.add_argument("--host", default=None, help="e.g. 0.0.0.0 to allow other devices on your network")
    a.add_argument("--port", type=int, default=None)

    b = sub.add_parser("api", help="start the HTTP API (FastAPI) used by the studio; protected by a pairing key, prints a connect link")
    b.add_argument("--host", default="127.0.0.1", help="keep 127.0.0.1 (this computer only) unless you know you need your network")
    b.add_argument("--port", type=int, default=8000)
    b.add_argument("--open", action="store_true", help="open the connect link in your default browser once the API is up")
    b.add_argument("--new-key", action="store_true", help="make a new pairing key (the old one, and every link signed with it, stops working)")
    b.add_argument("--no-key", action="store_true", help="run without a key: only this computer and the local dev studio (localhost:3000) can connect; "
                                                         "the hosted studio cannot. Only allowed with a loopback --host")

    u = sub.add_parser("up", help="run the API with a public HTTPS tunnel and an API key, and print a link that opens the hosted studio connected to it")
    u.add_argument("--port", type=int, default=8000)
    u.add_argument("--ui", default=os.environ.get("VOICE_CLONER_UI", ""), help="address of the hosted studio, e.g. https://voice-cloner-ten.vercel.app (or $VOICE_CLONER_UI)")
    u.add_argument("--no-tunnel", action="store_true", help="don't start cloudflared; only allow --ui and print the link for a local address")
    u.add_argument("--new-key", action="store_true", help="make a new pairing key (the old one stops working)")
    u.add_argument("--open", action="store_true", help="open the connect link in your default browser")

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

    m = sub.add_parser("mcp", help="MCP server so any LLM client can clone voices and speak (talks to the running API; needs no GPU)")
    m.add_argument("--transport", choices=["stdio", "http"], default="stdio", help="stdio for desktop/CLI clients (default); http for remote/URL clients")
    m.add_argument("--host", default="127.0.0.1", help="HTTP bind address; anything but loopback requires VOICE_CLONER_MCP_TOKEN")
    m.add_argument("--port", type=int, default=8765)
    m.add_argument("--api", default=None, help="Voice Cloner API URL (default $VOICE_CLONER_API or http://127.0.0.1:8000)")
    m.add_argument("--allowed-host", action="append", default=[], metavar="HOST", help="extra Host header to accept over HTTP, e.g. your tunnel's domain (repeatable)")

    g = sub.add_parser("agent", help="let a local LLM (Ollama / OpenAI-compatible) drive Voice Cloner with tool calls")
    g.add_argument("request", nargs="+", help="what you want done, in plain words")
    g.add_argument("--model", default=None, help="model name (must support tool calling; default $VOICE_CLONER_AGENT_MODEL or qwen2.5:7b)")
    g.add_argument("--ollama", default="http://127.0.0.1:11434", help="Ollama base URL")
    g.add_argument("--openai-url", default=None, help="use an OpenAI-compatible server instead, e.g. http://127.0.0.1:1234/v1")
    g.add_argument("--api", default=None, help="Voice Cloner API URL")
    g.add_argument("--max-steps", type=int, default=12)
    args = p.parse_args(argv)

    # These two are pure HTTP clients of the running API: never import the engine (torch) for them.
    if args.cmd == "mcp":
        from .mcp_server import serve
        return serve(args.transport, args.host, args.port, args.api, allowed_hosts=args.allowed_host, home=args.home)
    if args.cmd == "agent":
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "ollama_agent.py")
        if not os.path.exists(path): raise SystemExit("scripts/ollama_agent.py not found — run the agent from a source checkout of voice-cloner")
        spec = importlib.util.spec_from_file_location("ollama_agent", path); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        args.model = args.model or mod.DEFAULT_MODEL
        raise SystemExit(mod.main(args=args))

    from . import engine
    engine.configure(args.home, args.work_dir)

    if args.cmd in (None, "app"):
        from .app import launch
        launch(share=getattr(args, "share", False), server_name=getattr(args, "host", None), server_port=getattr(args, "port", None))
    elif args.cmd == "up":
        try: import uvicorn
        except ImportError: raise SystemExit("This needs extra packages: pip install -r requirements-api.txt")
        from . import launch
        key, _ = _pairing_key(launch, engine.HOME, args.new_key)
        from .api import HOSTED_UI as _hosted                      # (import order: the app reads its env when it is first built)
        ui = launch.origin_of(args.ui) if args.ui else _hosted
        os.environ["VOICE_CLONER_CORS"] = launch.cors_with(os.environ.get("VOICE_CLONER_CORS"), ui)
        proc, api_url = None, f"http://127.0.0.1:{args.port}"
        if not args.no_tunnel:
            try: proc, api_url = launch.start_tunnel(args.port)
            except RuntimeError as e: raise SystemExit(str(e))
            # the tunnel's hostname arrives in the Host header: allow exactly that name (DNS-rebinding check stays on)
            os.environ["VOICE_CLONER_ALLOWED_HOSTS"] = ",".join(filter(None, [os.environ.get("VOICE_CLONER_ALLOWED_HOSTS", ""),
                                                                               launch.urlsplit(api_url).hostname]))
        from . import api as api_mod
        app = api_mod.create_app()
        link = launch.connect_link(ui, api_url, pair=api_mod.new_pair_code())
        print("\n  API address :", api_url)
        print("  API key     :", key)
        print("\n  Open the studio already connected to this backend (the link works once, for 10 minutes):\n  ", link)
        print("\n  Keep this window open. Keep the key private: anyone with it can use your voices and GPU. Ctrl+C stops everything.\n")
        if args.open: launch.wait_and_open(link, "127.0.0.1", args.port)
        try: uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning", log_config=launch.uvicorn_log_config(),
                         proxy_headers=True, forwarded_allow_ips="127.0.0.1")     # real client address from the tunnel (lockout)
        finally:
            if proc: proc.terminate()
    elif args.cmd == "api":
        try: import uvicorn
        except ImportError: raise SystemExit("The API needs extra packages: pip install -r requirements-api.txt")
        from . import launch
        key, source = api_key_for(args, launch, engine.HOME)
        from .api import app, HOSTED_UI, new_pair_code
        print_banner(args, launch, key, source, HOSTED_UI, pair=new_pair_code() if key else "")
        # no proxy in front: never trust X-Forwarded-For (it would let anyone pick the address the lockout counts)
        uvicorn.run(app, host=args.host, port=args.port, log_level="info", log_config=launch.uvicorn_log_config(), proxy_headers=False)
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
