"""``python -m voice_cloner up``: run the API with a public HTTPS address so a hosted studio (Vercel) can reach it.

The GPU backend can't run on Vercel. This starts it on the GPU machine (your PC, a Colab T4, a rented box), puts a
Cloudflare quick tunnel in front of it, protects it with an API key and prints one link that opens the hosted studio
already pointed at this backend. Pure helpers live here so they can be tested without a GPU or a network.
"""
import os, re, secrets, shutil, subprocess, threading, time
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


def connect_link(ui, api, key=""):
    """Link to the hosted studio that configures itself. Everything is in the #fragment, so it never reaches a server log."""
    frag = f"api={quote(origin_of(api), safe='')}" + (f"&key={quote(key, safe='')}" if key else "")
    return f"{origin_of(ui)}/#{frag}"


def cors_with(existing, *origins):
    """VOICE_CLONER_CORS value that also allows the given studio origins."""
    items = [o.strip() for o in (existing or "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
    for o in origins:
        if o and o not in items: items.append(o)
    return ",".join(items)


def new_key(): return secrets.token_urlsafe(24)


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
