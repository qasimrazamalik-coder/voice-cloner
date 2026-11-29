"""``python -m voice_cloner up``: run the API with a public HTTPS address so a hosted studio (Vercel) can reach it.

The GPU backend can't run on Vercel. This starts it on the GPU machine (your PC, a Colab T4, a rented box), puts a
Cloudflare quick tunnel in front of it, protects it with an API key and prints one link that opens the hosted studio
already pointed at this backend. Pure helpers live here so they can be tested without a GPU or a network.
"""
import logging, os, re, secrets, shutil, subprocess, threading, time
from urllib.parse import quote, urlsplit

_TUNNEL_RE = re.compile(r"https://[a-z0-9\-]+\.trycloudflare\.com")


def tunnel_url_from(line):
    """The quick-tunnel address in one line of cloudflared output, or None."""
    m = _TUNNEL_RE.search(line or "")
    return m.group(0) if m else None


def origin_of(url):
    p = urlsplit(url.strip())
    if p.scheme not in ("http", "https") or not p.netloc: raise ValueError(f"not an http(s) address: {url!r}")
    return f"{p.scheme}://{p.netloc}"


def connect_link(ui, api, key="", pair=""):
    """Link to the hosted studio that configures itself. Everything is in the #fragment, so it never reaches a server log.
    Prefer ``pair`` (a one-time code the studio exchanges for the key via POST /api/pair) over putting the real ``key`` in it."""
    frag = f"api={quote(origin_of(api), safe='')}"
    if pair: frag += f"&pair={quote(pair, safe='')}"
    elif key: frag += f"&key={quote(key, safe='')}"
    return f"{origin_of(ui)}/#{frag}"


def cors_with(existing, *origins):
    """VOICE_CLONER_CORS value that also allows the given studio origins."""
    items = [o.strip() for o in (existing or "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
    for o in origins:
        if o and o not in items: items.append(o)
    return ",".join(items)


def new_key(): return secrets.token_urlsafe(32)


# ═════════════ pairing key: generated once, kept in <home>/.api_key (0600), reused ═════════════
KEY_FILE = ".api_key"
MIN_KEY_LEN = 24


def default_home(home=None):
    """Storage folder, worked out the same way as engine.configure() but without importing the engine (torch)."""
    return os.path.abspath(os.path.expanduser(home or os.environ.get("VOICE_CLONER_HOME") or "~/VoiceCloner"))


def key_path(home=None): return os.path.join(default_home(home), KEY_FILE)


def read_key(home=None):
    """The saved pairing key, or "" if there is none (or it is unreadable / too short to be one of ours)."""
    try:
        with open(key_path(home), encoding="utf-8") as fh: key = fh.read().strip()
    except OSError: return ""
    return key if len(key) >= MIN_KEY_LEN and re.fullmatch(r"[A-Za-z0-9_\-]+", key) else ""


def _write_private(path, text):
    """Write ``text`` so only the current user can read it (0600 on Linux/macOS; Windows keeps the user-profile ACLs)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp-{secrets.token_hex(4)}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh: fh.write(text + "\n")
        if os.name != "nt": os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try: os.remove(tmp)
        except OSError: pass
        raise


def load_or_create_key(home=None, rotate=False):
    """(key, path, created): the saved pairing key, a new one if there is none, or a fresh one when ``rotate``."""
    path = key_path(home)
    key = "" if rotate else read_key(home)
    if key:
        if os.name != "nt":
            try:
                if os.stat(path).st_mode & 0o077: os.chmod(path, 0o600)       # tighten a key file someone loosened
            except OSError: pass
        return key, path, False
    key = new_key()
    _write_private(path, key)
    return key, path, True


def is_loopback(host):
    h = (host or "").strip().strip("[]").lower()
    return h in ("localhost", "::1") or h.startswith("127.")


def wait_and_open(url, host, port, timeout=60):
    """Open ``url`` in the default browser once the API answers on host:port (in a background thread)."""
    import socket, webbrowser

    def run():
        end = time.time() + timeout
        target = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host.strip("[]")
        while time.time() < end:
            try:
                socket.create_connection((target, port), 0.5).close(); break
            except OSError: time.sleep(0.3)
        try: webbrowser.open(url)
        except Exception as e: print("  (could not open a browser:", e, ") — open the link above yourself.")
    t = threading.Thread(target=run, daemon=True); t.start(); return t


# ═════════════ logging: never print keys or link signatures ═════════════
_SECRET_QS = re.compile(r"(?i)(?<![\w%])((?:[\w]|%[0-9a-f]{2})+)=([^&\s\"']*)")
_SECRET_NAMES = {"key", "sig", "token", "api_key", "pair", "code"}


def scrub(text):
    """``text`` with the values of key= / sig= / token= / pair= query parameters replaced by ***. Parameter names are
    percent-decoded first, so ``%6Bey=`` is caught too."""
    from urllib.parse import unquote

    def sub(m):
        return f"{m.group(1)}=***" if unquote(m.group(1)).lower() in _SECRET_NAMES else m.group(0)
    return _SECRET_QS.sub(sub, str(text))


class ScrubSecrets(logging.Filter):
    """Logging filter that blanks key= / sig= values in a record's message and arguments (uvicorn's access log prints the full path)."""

    def filter(self, record):
        if isinstance(record.args, tuple) and record.args:
            record.args = tuple(scrub(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: scrub(v) if isinstance(v, str) else v for k, v in record.args.items()}
        if isinstance(record.msg, str) and "=" in record.msg: record.msg = scrub(record.msg)
        return True


def install_log_scrubber():
    """Attach the filter to uvicorn's loggers (idempotent)."""
    for name in ("uvicorn.access", "uvicorn.error", "uvicorn"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, ScrubSecrets) for f in lg.filters): lg.addFilter(ScrubSecrets())


def uvicorn_log_config():
    """uvicorn's default logging config with the secret scrubber on every handler (survives uvicorn's own dictConfig)."""
    import copy
    try: from uvicorn.config import LOGGING_CONFIG
    except ImportError: return None
    cfg = copy.deepcopy(LOGGING_CONFIG)
    cfg.setdefault("filters", {})["scrub_secrets"] = {"()": "voice_cloner.launch.ScrubSecrets"}
    for h in cfg.get("handlers", {}).values(): h.setdefault("filters", []).append("scrub_secrets")
    return cfg


def start_tunnel(port, timeout=40):
    """Start ``cloudflared tunnel`` and return (process, public_url). Raises RuntimeError with what to do if it can't."""
    exe = shutil.which("cloudflared") or (os.path.join(os.getcwd(), "cloudflared") if os.path.exists("cloudflared") else None)
    if not exe:
        raise RuntimeError("cloudflared is not installed. Get it from https://github.com/cloudflare/cloudflared/releases "
                           "(or `winget install Cloudflare.cloudflared` / `brew install cloudflared`), then run this again. "
                           "Or skip --tunnel and expose the API yourself.")
    proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    found, lines = [], []

    def pump():
        for line in proc.stdout:
            lines.append(line)
            u = tunnel_url_from(line)
            if u and not found: found.append(u)
    threading.Thread(target=pump, daemon=True).start()
    end = time.time() + timeout
    while time.time() < end and not found and proc.poll() is None: time.sleep(0.2)
    if not found:
        proc.terminate()
        raise RuntimeError("cloudflared did not give a public address in time:\n" + "".join(lines[-8:]))
    return proc, found[0]
