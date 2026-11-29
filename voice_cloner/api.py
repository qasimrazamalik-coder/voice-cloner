"""Voice Cloner HTTP API (FastAPI) — the backend for the Next.js studio in ``web/``.

    python -m voice_cloner api [--host 127.0.0.1] [--port 8000]

Everything that touches a model runs as a *job* on a single worker thread (one GPU job at a time, because the
engine keeps one loaded model and one studio session). A job streams events (progress, log, audio, result) that the
browser reads over Server-Sent Events: ``POST`` an action → get ``{"job_id"}`` → ``GET /api/jobs/{id}/events``.

Security model (see SECURITY.md): ``python -m voice_cloner api`` always runs with a pairing key (X-API-Key header, or a
short-lived signed link from POST /api/sign for <audio>/EventSource/downloads). Key-less mode exists only for --no-key on
loopback and for the CPU test stub: it answers this computer only and refuses every non-local browser origin.
"""
import base64, hashlib, ipaddress, contextvars, hmac, json, logging, os, re, secrets, shutil, tempfile, threading, time, types, uuid
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from . import __version__, disclosure
from . import engine as E
from . import rag, routes_audio, routes_captures
from .guardrails import GuardrailError, check_text, ensure_allowed, require_consent

# ═════════════ jobs: one at a time, events streamed to the browser ═════════════
JOBS = {}
JOBS_LOCK = threading.Lock()
WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vc-gpu")
MAX_JOBS = 50
FINAL = ("done", "error", "cancelled")

# Studio state (E.S) is one global dict inside the engine. Each browser keeps its own copy here and the worker swaps it in
# around every job, so two tabs (or two people) never overwrite each other's retake session.
SESSIONS = {}
MAX_SESSIONS = 20
CURRENT_SID = contextvars.ContextVar("vc_sid", default="default")
CURRENT_CLIENT = contextvars.ContextVar("vc_client", default="local")      # client IP of the request that queues a job
REQUEST_TMP = contextvars.ContextVar("vc_request_tmp", default=None)       # upload folders made while handling this request

log = logging.getLogger("voice_cloner.api")


def max_jobs_per_client():
    """Queued + running GPU jobs one client may have at once (VOICE_CLONER_MAX_JOBS_PER_CLIENT, default 3)."""
    try: return max(1, int(os.environ.get("VOICE_CLONER_MAX_JOBS_PER_CLIENT", "3")))
    except ValueError: return 3


class JobCancelled(Exception):
    pass


class Job:
    def __init__(self, kind, sid="default", client="local"):
        self.id, self.kind, self.status, self.sid, self.client = uuid.uuid4().hex[:12], kind, "queued", sid, client
        self.events, self.cond, self.created = [], threading.Condition(), time.time()
        self.result, self.error, self.started, self.finished = None, None, None, None
        self.cancelled, self.future = False, None

    def emit(self, type_, **data):
        with self.cond:
            self.events.append({"type": type_, **data}); self.cond.notify_all()

    def finish(self, status, **data):
        with self.cond:
            self.status, self.finished = status, time.time()
            self.events.append({"type": "done" if status == "done" else "error", **data}); self.cond.notify_all()

    def check(self):
        if self.cancelled: raise JobCancelled()


def jobs_dir():
    d = os.path.join(E.HOME, "jobs"); os.makedirs(d, exist_ok=True); return d


def persist(job):
    """Final state goes to disk so a page refresh or an API restart can still find the result."""
    try:
        rec = {"id": job.id, "kind": job.kind, "status": job.status, "result": job.result, "message": job.error,
               "created": job.created, "started": job.started, "finished": job.finished}
        json.dump(rec, open(os.path.join(jobs_dir(), job.id + ".json"), "w", encoding="utf-8"), ensure_ascii=False, default=str)
        keep = sorted(os.listdir(jobs_dir()))[:-200]
        for f in keep: os.remove(os.path.join(jobs_dir(), f))
    except OSError as e:
        print("⚠️ could not save job state:", e)


def log_job(job):
    """One JSON line per finished job → /api/metrics. Gives you the data to tune quality, speed and fallbacks."""
    try:
        rec = {"ts": round(time.time()), "kind": job.kind, "status": job.status,
               "seconds": round((job.finished or time.time()) - (job.started or job.created), 2)}
        parts = (job.result or {}).get("parts") if isinstance(job.result, dict) else None
        if parts:
            rec["parts"] = len(parts); rec["badges"] = [p["badge"] for p in parts]; rec["models"] = [p["model"] for p in parts]
        d = os.path.join(E.HOME, "logs"); os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "jobs.jsonl"), "a", encoding="utf-8") as fh: fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as e:
        print("⚠️ could not write job log:", e)


def active_before(job):
    return sum(1 for j in JOBS.values() if j.created < job.created and j.status in ("queued", "running"))


def submit(kind, fn):
    """Queue ``fn(job)``; its return value becomes the job result. Exceptions become an ``error`` event.
    Refuses with 429 when this client already has max_jobs_per_client() jobs queued or running."""
    client, cap = CURRENT_CLIENT.get(), max_jobs_per_client()
    job = Job(kind, CURRENT_SID.get(), client)
    with JOBS_LOCK:
        mine = sum(1 for j in JOBS.values() if j.client == client and j.status in ("queued", "running"))
        if mine >= cap:
            for folder in REQUEST_TMP.get() or []: shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(429, f"You already have {mine} job(s) waiting or running (limit {cap} per client). "
                                     "Wait for one to finish or cancel it, then try again.", headers={"Retry-After": "10"})
        JOBS[job.id] = job
        for old in sorted(JOBS.values(), key=lambda j: j.created)[:-MAX_JOBS]:
            if old.status in FINAL: JOBS.pop(old.id, None)

    def run():
        if job.cancelled:
            return
        job.status, job.started = "running", time.time()
        E.S.clear(); E.S.update(SESSIONS.get(job.sid, {}))
        try:
            job.result = fn(job)
            job.finish("done", result=job.result)
        except JobCancelled:
            job.error = "Cancelled"; job.finish("cancelled", message="Cancelled")
        except Exception as e:  # noqa: BLE001 — every failure must reach the browser as a message
            print("⚠️ job", job.kind, repr(e))
            job.error = f"{type(e).__name__}: {e}"; job.finish("error", message=job.error)
        finally:
            SESSIONS[job.sid] = dict(E.S)
            while len(SESSIONS) > MAX_SESSIONS: SESSIONS.pop(next(iter(SESSIONS)))
            persist(job); log_job(job)

    ahead = active_before(job)
    if ahead: job.emit("progress", frac=0, desc=f"Queued — {ahead} job(s) ahead")
    job.future = WORKER.submit(run)
    return job


def cancel_job(job):
    """Queued jobs never start. A running job stops at its next progress step (between sentences); training is stopped directly."""
    if job.status in FINAL: return job.status
    job.cancelled = True
    if job.future and job.future.cancel():
        job.finish("cancelled", message="Cancelled"); job.error = "Cancelled"; persist(job); log_job(job)
    elif job.kind == "train":
        E.stop_training()
    return job.status


def progress_cb(job):
    def cb(frac, desc=""):
        job.check()
        job.emit("progress", frac=round(float(frac), 3), desc=desc)
    return cb


def get_job(job_id):
    job = JOBS.get(job_id)
    if not job: raise HTTPException(404, "Unknown job")
    return job


def stored_job(job_id):
    safe_id(job_id, "job")
    try: return json.load(open(os.path.join(jobs_dir(), job_id + ".json"), encoding="utf-8"))
    except (OSError, ValueError): return None


# ═════════════ helpers ═════════════
SAFE_ID = re.compile(r"[\w\-]{1,80}")


def safe_id(value, what="name"):
    if not value or not SAFE_ID.fullmatch(value): raise HTTPException(400, f"Invalid {what}")
    return value


def upload_limit():
    try: return int(float(os.environ.get("VOICE_CLONER_MAX_UPLOAD_MB", "300")) * 1024 * 1024)
    except ValueError: return 300 * 1024 * 1024


def save_upload(upload: UploadFile, folder):
    ext = os.path.splitext(upload.filename or "")[1].lower()[:8] or ".bin"
    path = os.path.join(folder, uuid.uuid4().hex[:8] + ext)
    limit, n = upload_limit(), 0
    with open(path, "wb") as fh:
        while True:
            chunk = upload.file.read(1 << 20)
            if not chunk: break
            n += len(chunk)
            if n > limit:
                fh.close()
                try: os.remove(path)
                except OSError: pass
                raise HTTPException(413, f"Upload too large (limit {limit // 2**20} MB)")
            fh.write(chunk)
    return path


def tmp_folder():
    d = tempfile.mkdtemp(prefix="vc_up_")
    made = REQUEST_TMP.get()
    if made is not None: made.append(d)          # removed again if the job is refused (per-client job cap)
    return d


def check_choices(model=None, adapter=None):
    """Only registered speech models and trained adapters may be loaded through the API — never an arbitrary Hugging Face repo
    or a path (``../``). 400 otherwise."""
    if model is not None:
        ok = model == E.AUTO or model in E.MODELS or model in {m["id"] for m in E.MODELS.values()}
        if not ok: raise HTTPException(400, f"Unknown model. Use {E.AUTO!r} or one of: {', '.join(E.MODELS)} (see GET /api/status).")
    if adapter is not None and adapter != E.BASE_ONLY and adapter not in E.list_adapters():
        raise HTTPException(400, f"Unknown adapter. Use {E.BASE_ONLY!r} or a trained adapter from GET /api/status.")


def lang_code(language):
    return E.LANG.get(language)


def heard_text(md):
    """The transcript part of a speak_to_clone status line ("🗣️ **Heard:** …")."""
    return md.split("**Heard:**", 1)[-1].strip() if md else ""


def resolve_choice(quality, style=None):
    q = next((k for k in E.QUALITY if k.lower().startswith(quality.lower())), None)
    if not q: raise HTTPException(400, f"quality must be one of {[k.split(' ')[0] for k in E.QUALITY]}")
    return q


def pcm_event(job, sr_audio):
    sr, pcm = sr_audio
    job.emit("audio", sr=int(sr), pcm=base64.b64encode(pcm.tobytes()).decode())


def parts_payload(state=None):
    state = E.S if state is None else state
    spans = state.get("spans") or []
    return [{"index": i + 1, "start": round(spans[i][0], 2) if i < len(spans) else None, "end": round(spans[i][1], 2) if i < len(spans) else None, "text": c["text"], "spoken": c["spoken"], "sim": c["sim"], "err": c["err"],
             "badge": E.badge(c["sim"], c["err"]), "model": c.get("model", E.MODEL_ID), "heard": c.get("heard")}
            for i, c in enumerate(state.get("chunks", []))]


def render_payload(wav_path):
    stamp = os.path.splitext(os.path.basename(wav_path))[0]
    return {"stamp": stamp, "parts": parts_payload(), "files": history_files(stamp)}


def history_files(stamp):
    return {ext: f"/api/history/{stamp}/{ext}" for ext in ("wav", "mp3", "srt") if os.path.exists(f"{E.HISTORY}/{stamp}.{ext}")}


def multi_url(stamp, name): return f"/api/multi/{stamp}/{name}"


def multi_payload(res):
    """Engine multi result (file names relative to its folder) → the same dict with fetchable URLs."""
    stamp = res["stamp"]
    urls = lambda files: {k: multi_url(stamp, v) for k, v in files.items()}
    out = {**res, "zip": multi_url(stamp, res["zip"])}
    if res["mode"] == "simultaneous":
        out["takes"] = [{**t, "files": urls(t["files"])} for t in res["takes"]]
        out["mix"] = urls(res["mix"]) if res.get("mix") else None
    else:
        out["files"] = urls(res["files"])
        out["lines"] = [{**l, "file": multi_url(stamp, l["file"])} for l in res["lines"]]
    return out


# ═════════════ request models ═════════════
class Advanced(BaseModel):
    """Optional generation overrides (see E.ADVANCED / GET /api/status "advanced"). Absent or null = follow the quality preset."""
    model_config = ConfigDict(extra="forbid")
    takes: StrictInt | None = Field(None, ge=E.ADVANCED["takes"]["min"], le=E.ADVANCED["takes"]["max"])
    steps: StrictInt | None = Field(None, ge=E.ADVANCED["steps"]["min"], le=E.ADVANCED["steps"]["max"])
    escalate: StrictBool | None = None
    split_retry: StrictBool | None = None


class SharedSettings(BaseModel):
    language: str = Field("Urdu", pattern="^(Urdu|English)$")
    adapter: str = E.BASE_ONLY
    quality: str = "Final"
    speed: float = Field(1.0, ge=0.5, le=1.5)
    pause_scale: float = Field(1.0, ge=0.2, le=3.0)
    model: str = E.AUTO
    fallback: bool = True
    denoise: bool = True
    advanced: Advanced | None = None

    def adv(self): return self.advanced.model_dump(exclude_none=True) if self.advanced else None


class RenderSettings(SharedSettings):
    voice: str


class GenerateBody(RenderSettings):
    text: str = Field(..., min_length=1, max_length=20000)


class BatchBody(RenderSettings):
    scripts: str = Field(..., min_length=1, max_length=200000)


LIM = E.MULTI_LIMITS


class MultiLine(BaseModel):
    voice: str
    text: str = Field(..., min_length=1, max_length=LIM["line_chars"])


class MultiBody(SharedSettings):
    mode: Literal["simultaneous", "consecutive"]
    voices: list[str] | None = Field(None, min_length=2, max_length=LIM["max_voices"])
    text: str | None = Field(None, min_length=1, max_length=LIM["sim_text_chars"])
    mix: bool = False
    lines: list[MultiLine] | None = Field(None, min_length=1, max_length=LIM["max_lines"])
    gap: float = Field(0.4, ge=0.0, le=3.0)

    @model_validator(mode="after")
    def _mode_fields(self):
        if self.mode == "simultaneous":
            if not self.voices: raise ValueError(f"simultaneous mode needs 'voices': a list of 2 to {E.MULTI_MAX_VOICES} saved voices")
            if self.text is None or not self.text.strip(): raise ValueError("simultaneous mode needs 'text' (1 to 5000 characters)")
            if len(set(self.voices)) != len(self.voices): raise ValueError("'voices' must not repeat a voice")
            total = len(self.voices) * len(self.text)
            if total > LIM["sim_total_chars"]:
                raise ValueError(f"too much work: voices × text length must be at most {LIM['sim_total_chars']} characters "
                                 f"(now {len(self.voices)} × {len(self.text)} = {total})")
        else:
            if not self.lines: raise ValueError(f"consecutive mode needs 'lines': 1 to {E.MULTI_MAX_LINES} items of {{voice, text}}")
            total = sum(len(l.text) for l in self.lines)
            if total > LIM["dialogue_total_chars"]:
                raise ValueError(f"dialogue too long: all lines together must be at most {LIM['dialogue_total_chars']} characters (now {total})")
        return self


class RetakeBody(BaseModel):
    index: int = Field(..., ge=1)
    text: str = ""


class LiveBody(BaseModel):
    voice: str
    text: str = Field(..., min_length=1, max_length=5000)
    language: str = Field("Urdu", pattern="^(Urdu|English)$")
    adapter: str = E.BASE_ONLY
    model: str = E.AUTO
    fast: bool = True
    denoise: bool = True


class TrainBody(BaseModel):
    name: str
    steps: int = Field(1500, ge=50, le=50000)
    lora_r: int = Field(32, ge=4, le=128)
    lora_alpha: int = Field(64, ge=4, le=256)
    lora_dropout: float = Field(0.05, ge=0.0, le=0.3)
    targets: str = "Attention + MLP (stronger)"
    lr: float = Field(1e-4, gt=0, le=1e-2)
    batch_tokens: int = Field(4096, ge=1024, le=8192)
    grad_acc: int = Field(2, ge=1, le=8)
    warmup: float = Field(0.02, ge=0.0, le=0.1)
    save_every: int = Field(250, ge=50)
    resume: bool = False
    patience: int = Field(0, ge=0, le=20)       # stop early after this many test-loss checks without improvement (0 = off)


class EvalBody(BaseModel):
    name: str
    n_sentences: int = Field(4, ge=2, le=10)


class QualityEvalBody(BaseModel):
    voice: str
    language: str = "Urdu"
    adapter: str = E.BASE_ONLY
    model: str = E.AUTO
    quality: str = "Final — best quality"
    fallback: bool = True
    label: str = ""
    limit: int | None = Field(None, ge=1, le=12)


class CompareEvalBody(BaseModel):
    a: str
    b: str


class ScoreCandidatesBody(BaseModel):
    language: str = "Urdu"
    n_sentences: int = Field(5, ge=2, le=12)


class ClipFix(BaseModel):
    id: str
    text: str


class PronBody(BaseModel):
    rules: str = Field("", max_length=50000)


class PairBody(BaseModel):
    code: str = Field(..., min_length=1, max_length=128)


class SignBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paths: list[str] | None = Field(None, max_length=200)
    path: str | None = Field(None, max_length=2048)
    expires_in: int = Field(3600, ge=60, le=24 * 3600)      # seconds; default 1 h, at most 24 h


# ═════════════ app ═════════════
HOSTED_UI = "https://voice-cloner-ten.vercel.app"      # the public studio; it talks to the backend the user runs


def default_origins():
    """Browser origins allowed when VOICE_CLONER_CORS is not set: the local dev studio and the hosted studio
    (VOICE_CLONER_UI replaces the hosted address, e.g. for your own Vercel deployment; an empty value leaves it out)."""
    from .launch import origin_of
    ui = os.environ.get("VOICE_CLONER_UI")
    hosted = HOSTED_UI if ui is None else ""
    if ui is not None and ui.strip():
        try: hosted = origin_of(ui)
        except ValueError:
            hosted = HOSTED_UI
            print(f"⚠️ VOICE_CLONER_UI={ui!r} is not an http(s) address (e.g. https://your-studio.vercel.app) — ignored; "
                  f"allowing the default hosted studio {HOSTED_UI} instead.")
    return ["http://localhost:3000", "http://127.0.0.1:3000"] + ([hosted] if hosted else [])


class PrivateNetworkAccess:
    """ASGI middleware: answer Chrome's Private Network Access preflight (a public https page calling localhost) with
    ``Access-Control-Allow-Private-Network: true`` — only for an allowed origin."""

    def __init__(self, app, origins=()):
        self.app, self.allowed = app, set(origins)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "OPTIONS": return await self.app(scope, receive, send)
        hdrs = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        if hdrs.get("access-control-request-private-network", "").lower() != "true" or hdrs.get("origin") not in self.allowed:
            return await self.app(scope, receive, send)

        async def send_pna(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": list(message.get("headers", [])) + [(b"access-control-allow-private-network", b"true")]}
            await send(message)
        # CORSMiddleware answers the rest of the preflight. Newer Starlette refuses a private-network request it was not told
        # to allow (and would allow it for every origin if told), so the request header is taken off for allowed origins only.
        inner = {**scope, "headers": [(k, v) for k, v in scope.get("headers", []) if k.lower() != b"access-control-request-private-network"]}
        return await self.app(inner, receive, send_pna)


# ═════════════ signed links (no key in URLs) ═════════════
SIG_DEFAULT_TTL, SIG_MAX_TTL = 3600, 24 * 3600
LOCKOUT_FAILS, LOCKOUT_WINDOW, LOCKOUT_SECONDS = 10, 300, 300


SIG_UNBOUND_PARAMS = ("sig", "exp", "after")       # `after` is changed by EventSource on reconnect, so it is not signed
_EXP_RE = re.compile(r"[0-9]{1,12}")


def canonical_query(pairs):
    """The query parameters a signature covers: every (name, value) except sig/exp/after, sorted, URL-encoded."""
    return urlencode(sorted((k, v) for k, v in pairs if k not in SIG_UNBOUND_PARAMS))


def sign_token(key, method, path, exp, query=""):
    """urlsafe-b64 HMAC-SHA256(key, "METHOD|path|canonical query|exp"); ``path`` is the decoded URL path."""
    mac = hmac.new(key.encode(), f"{method.upper()}|{path}|{query}|{int(exp)}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def check_signature(key, method, path, sig, exp, now=None, query=""):
    """"ok" | "expired" | "bad" for a ?sig=&exp= pair on a GET/HEAD request (HEAD uses the GET signature).
    ``query`` is canonical_query() of the request's parameters."""
    if not sig or not exp or not _EXP_RE.fullmatch(str(exp)) or len(str(sig)) > 128: return "bad"
    exp_i = int(exp)
    want = sign_token(key, "GET" if method.upper() in ("GET", "HEAD") else method, path, exp_i, query)
    if not hmac.compare_digest(want.encode(), str(sig).encode()): return "bad"
    now = time.time() if now is None else now
    if exp_i < now: return "expired"
    if exp_i > now + SIG_MAX_TTL + 60: return "bad"                   # a valid MAC can only come from us, but cap it anyway
    return "ok"


# ═════════════ one-time pairing codes (the real key never goes in a URL) ═════════════
PAIR_TTL = 600
PAIR_CODES, PAIR_USED, PAIR_LOCK = {}, {}, threading.Lock()


def new_pair_code(ttl=PAIR_TTL):
    """A fresh single-use pairing code, valid ``ttl`` seconds. Kept in memory only."""
    code = secrets.token_urlsafe(16)
    now = time.time()
    with PAIR_LOCK:
        for d in (PAIR_CODES, PAIR_USED):
            for k in [k for k, t in d.items() if t <= now]: d.pop(k, None)
        PAIR_CODES[code] = now + ttl
    return code


def redeem_pair_code(code):
    """"ok" (and the code is spent) | "used" | "bad" (unknown or expired). Constant-time lookup."""
    now, found = time.time(), None
    with PAIR_LOCK:
        for k in list(PAIR_CODES):
            if hmac.compare_digest(k.encode(), code.encode()): found = k
        if found and PAIR_CODES[found] > now:
            del PAIR_CODES[found]; PAIR_USED[found] = now + PAIR_TTL; return "ok"
        if found: PAIR_CODES.pop(found, None)
        if any(hmac.compare_digest(k.encode(), code.encode()) for k in PAIR_USED): return "used"
    return "bad"


def is_local_origin(origin):
    """True for browser origins on this computer (the dev studio on localhost / 127.0.0.1, any port)."""
    try: host = (urlsplit(origin).hostname or "").lower()
    except ValueError: return False
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")


def _is_loopback_client(host):
    if host in ("testclient", "localhost"): return True          # Starlette's TestClient
    try: return ipaddress.ip_address((host or "").split("%")[0]).is_loopback
    except ValueError: return False


SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}
_DOWNLOAD_TYPES = ("application/zip", "text/plain", "application/x-subrip", "text/srt", "text/vtt")


def harden(response, path):
    """Security headers on every response; no-store on API JSON; attachment for zip/srt/txt downloads (audio stays inline)."""
    for k, v in SECURITY_HEADERS.items(): response.headers[k] = v
    if not path.startswith("/api/"): return response
    ctype = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype in ("application/json", "text/event-stream"): response.headers["Cache-Control"] = "no-store"
    if ctype in _DOWNLOAD_TYPES and "content-disposition" not in response.headers:
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", path.rstrip("/").rsplit("/", 1)[-1]) or "download"
        response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


def _host_of(header):
    host = (header or "").rsplit("@", 1)[-1]
    return (host[1:].split("]")[0] if host.startswith("[") else host.rsplit(":", 1)[0] if host.count(":") == 1 else host).lower()


def _cross_site_without_origin(request):
    """A no-cors browser load from another site (<img>, <audio>, <link>…): Sec-Fetch-Site: cross-site and no Origin header."""
    return request.headers.get("sec-fetch-site", "").lower() == "cross-site" and not request.headers.get("origin")


def create_app():
    app = FastAPI(title="Voice Cloner API", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    env_cors = os.environ.get("VOICE_CLONER_CORS")
    origins = [o.strip() for o in env_cors.split(",") if o.strip()] if env_cors is not None else default_origins()
    api_key = os.environ.get("VOICE_CLONER_API_KEY", "").strip()
    if not api_key:
        # Key-less: only the local studio. A hosted page (or anything compromising it) must never drive this backend.
        origins = [o for o in origins if is_local_origin(o)]
    max_upload = int(float(os.environ.get("VOICE_CLONER_MAX_UPLOAD_MB", "300")) * 1024 * 1024)
    rate = int(os.environ.get("VOICE_CLONER_RATE", "120"))            # write requests per minute per client
    hits, pair_hits = defaultdict(deque), defaultdict(deque)
    fails, locked = defaultdict(deque), {}                             # failed-auth times / lockout end, per client IP
    warned, last_prune = set(), [time.time()]
    extra_hosts = {h.strip().lower() for h in os.environ.get("VOICE_CLONER_ALLOWED_HOSTS", "").split(",") if h.strip()}
    app.state.guard_tables = {"hits": hits, "pair_hits": pair_hits, "fails": fails, "locked": locked}   # for tests / diagnostics
    from .launch import install_log_scrubber
    install_log_scrubber()

    def host_ok(host):
        if host in ("localhost", "testserver") or host.endswith(".localhost") or host in extra_hosts: return True
        try: ipaddress.ip_address(host); return True          # a rebinding attack needs a hostname, never an IP literal
        except ValueError: return False

    def refuse(status, detail, headers=None):
        return JSONResponse({"detail": detail}, status_code=status, headers=headers)

    def prune(now):
        """Drop idle per-client entries now and then, so the dicts cannot grow without bound."""
        if now - last_prune[0] < 60: return
        last_prune[0] = now
        for d, age in ((hits, 60), (pair_hits, 60), (fails, LOCKOUT_WINDOW)):
            for k in [k for k, q in d.items() if not q or now - q[-1] > age]: d.pop(k, None)
        for k in [k for k, t in locked.items() if t <= now]: locked.pop(k, None)

    def is_locked(ip, now):
        until = locked.get(ip)
        return until and until > now

    def locked_response(ip, now):
        return refuse(429, "Too many wrong API keys from this address. Wait a few minutes, then use the right key.",
                      {"Retry-After": str(int(locked[ip] - now) + 1)})

    def auth_failed(request, ip, now):
        """Count a wrong key / bad signature / bad pairing code — except no-cors loads from another site, which any web page
        can trigger (<img src=…?key=wrong>) and which must not be able to lock the owner out."""
        if _cross_site_without_origin(request): return
        q = fails[ip]
        while q and now - q[0] > LOCKOUT_WINDOW: q.popleft()
        q.append(now)
        if len(q) >= LOCKOUT_FAILS:
            locked[ip] = now + LOCKOUT_SECONDS; q.clear()
            log.warning("Too many wrong API keys from %s — refusing wrong keys from it for %d minutes", ip, LOCKOUT_SECONDS // 60)

    def failure(request, ip, now, status, detail):
        if is_locked(ip, now): return locked_response(ip, now)
        auth_failed(request, ip, now)
        return refuse(status, detail)

    def authenticate(request, ip, now):
        """None if the request may pass, else the error response. Valid credentials always pass, even during a lockout;
        the lockout only short-circuits failures. Missing credentials and expired links are not counted."""
        header = request.headers.get("x-api-key")
        if header is not None:
            if hmac.compare_digest(header.strip().encode(), api_key.encode()): return None
            return failure(request, ip, now, 401, "API key missing or wrong")
        qp = request.query_params
        if request.method in ("GET", "HEAD") and (qp.get("sig") or qp.get("exp")):
            query = canonical_query(parse_qsl(request.scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True))
            verdict = check_signature(api_key, request.method, request.scope["path"], qp.get("sig"), qp.get("exp"), now, query)
            if verdict == "ok": return None
            if verdict == "expired": return refuse(401, "This link has expired. Ask the backend for a new one (POST /api/sign).")
            return failure(request, ip, now, 401, "Invalid link signature")
        if qp.get("key") is not None:                     # deprecated: keys in URLs leak into history, logs and Referer
            if "key-in-url" not in warned:
                warned.add("key-in-url")
                log.warning("A client sent the API key in the URL (?key=). This is deprecated and will stop working in a "
                            "future release: send the X-API-Key header, or use signed links from POST /api/sign.")
            if hmac.compare_digest(qp.get("key", "").encode(), api_key.encode()): return None
            return failure(request, ip, now, 401, "API key missing or wrong")
        return refuse(401, "API key missing or wrong")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.scope["path"]
        ip = request.client.host if request.client else "?"
        if request.method != "OPTIONS" and path.startswith("/api/") and path != "/api/health":
            now = time.time(); prune(now)
            host = _host_of(request.headers.get("host"))
            if not host_ok(host):              # DNS rebinding: checked with and without a key
                return harden(refuse(403, f"Host {host!r} is not allowed. Use localhost / an IP address, or list the name in "
                                          "VOICE_CLONER_ALLOWED_HOSTS."), path)
            if not api_key:
                if not _is_loopback_client(ip):
                    return harden(refuse(403, "This backend runs without a key, so it only answers this computer. "
                                              "Start it normally (python -m voice_cloner api) to get a pairing key."), path)
                origin = request.headers.get("origin")
                if (origin and not is_local_origin(origin)) or _cross_site_without_origin(request):
                    return harden(refuse(403, "This backend runs without a key, so it only accepts the studio running on this "
                                              "computer (localhost / 127.0.0.1). Start it with a key (the default: python -m "
                                              "voice_cloner api) and use the connect link it prints."), path)
            elif path == "/api/pair" and request.method == "POST":
                q = pair_hits[ip]                         # open endpoint: its own small rate limit (bad codes also count to lockout)
                while q and now - q[0] > 60: q.popleft()
                if len(q) >= 10: return harden(refuse(429, "Too many pairing attempts — wait a minute.", {"Retry-After": "30"}), path)
                q.append(now)
            else:
                denied = authenticate(request, ip, now)
                if denied is not None: return harden(denied, path)
            if request.method in ("POST", "PUT", "DELETE"):
                try: declared = int(request.headers.get("content-length") or 0)
                except ValueError: return harden(refuse(400, "Bad Content-Length"), path)
                if declared > max_upload:
                    return harden(refuse(413, f"Upload too large (limit {max_upload // 2**20} MB)"), path)
                q = hits[ip]
                while q and now - q[0] > 60: q.popleft()
                if len(q) >= rate:
                    return harden(refuse(429, "Too many requests — slow down", {"Retry-After": "10"}), path)
                q.append(now)
        sid = request.headers.get("x-session") or request.query_params.get("session") or "default"
        CURRENT_SID.set(sid if SAFE_ID.fullmatch(sid) else "default")
        CURRENT_CLIENT.set(ip)
        REQUEST_TMP.set([])
        return harden(await call_next(request), path)

    # CORS goes on last so it is the outermost layer: even a 401/429 reaches the browser as a readable error.
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])
    # Outside CORS, so the PNA header is added to the preflight answer CORSMiddleware writes.
    app.add_middleware(PrivateNetworkAccess, origins=origins)

    @app.get("/api/health")
    def health(): return {"ok": True, "auth_required": bool(api_key), "version": __version__}

    @app.post("/api/pair")
    def pair(b: PairBody, request: Request):
        """Exchange a one-time pairing code (from the connect link) for the API key. Open endpoint; each code works once."""
        if not api_key: raise HTTPException(409, "This backend runs without a key, so there is nothing to pair.")
        ip, now = request.client.host if request.client else "?", time.time()
        verdict = redeem_pair_code(b.code)
        if verdict == "ok":
            log.info("A device paired with a one-time code")
            return {"key": api_key}
        if is_locked(ip, now): return locked_response(ip, now)
        auth_failed(request, ip, now)
        if verdict == "used": raise HTTPException(410, "This pairing code was already used. Make a new one (Settings → pair "
                                                       "another device, or restart the backend) — or enter the API key by hand.")
        raise HTTPException(401, "This pairing code is wrong or has expired (codes work once, for 10 minutes).")

    @app.post("/api/pair/new")
    def pair_new(request: Request):
        """A fresh one-time pairing code (needs the key), e.g. to connect another device from Settings."""
        if not api_key: raise HTTPException(409, "This backend runs without a key, so there is nothing to pair.")
        from .launch import connect_link
        code = new_pair_code()
        out = {"code": code, "expires_in": PAIR_TTL}
        ui = os.environ.get("VOICE_CLONER_UI")
        ui = HOSTED_UI if ui is None else ui.strip()
        if ui:
            try: out["link"] = connect_link(ui, str(request.base_url), pair=code)
            except ValueError: pass
        return out

    def gettable(path):
        from starlette.routing import Match
        scope = {"type": "http", "path": path, "method": "GET", "root_path": "", "query_string": b"", "headers": []}
        return any(r.matches(scope)[0] == Match.FULL for r in app.router.routes)

    @app.post("/api/sign")
    def sign(b: SignBody):
        """Short-lived signed URLs for GET paths, so <audio src>, EventSource and downloads never carry the key."""
        wanted = list(b.paths or []) + ([b.path] if b.path else [])
        if not wanted: raise HTTPException(400, "Give 'paths' (a list of /api/... paths) or 'path'.")
        if len(wanted) > 200: raise HTTPException(400, "At most 200 paths per request.")
        exp = int(time.time()) + b.expires_in
        urls = {}
        for raw in wanted:
            if not isinstance(raw, str) or len(raw) > 2048 or not raw.startswith("/api/") or "#" in raw or "\\" in raw:
                raise HTTPException(400, f"Not a signable path: {str(raw)[:80]!r} (must start with /api/)")
            p, _, query = raw.partition("?")
            decoded = unquote(p)
            if ".." in decoded.split("/") or decoded in ("/api/sign", "/api/pair", "/api/pair/new") or not gettable(decoded):
                raise HTTPException(400, f"Not a signable path: {raw[:80]!r} (no GET endpoint has this address)")
            params = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True) if k not in ("sig", "exp", "key")]
            if api_key:
                tok = sign_token(api_key, "GET", decoded, exp, canonical_query(params))
                params += [("sig", tok), ("exp", str(exp))]
            urls[raw] = p + ("?" + urlencode(params) if params else "")
        out = {"urls": urls, "exp": exp if api_key else None}
        if b.path and not b.paths: out["url"] = urls[b.path]
        return out

    # ---------- meta ----------
    @app.get("/api/status")
    def status():
        return {"version": __version__, "gpu": E.gpu_status(), "languages": list(E.LANG),
                "models": [{"label": k, "id": v["id"], "langs": list(v["langs"])} for k, v in E.MODELS.items()], "auto": E.AUTO,
                "adapters": E.list_adapters(), "voices": E.list_voices(), "datasets": E.list_datasets(),
                "quality": [k for k in E.QUALITY], "styles": {k: {"speed": v[0], "pause": v[1]} for k, v in E.STYLE.items()},
                "train_presets": E.TRAIN_PRESETS, "base_adapter": E.BASE_ONLY, "advanced": E.ADVANCED, "multi_limits": E.MULTI_LIMITS,
                "busy": any(j.status in ("queued", "running") for j in JOBS.values())}

    @app.post("/api/selftest")
    def selftest():
        return {"job_id": submit("selftest", lambda job: E.self_test()).id}

    # ---------- jobs ----------
    @app.get("/api/jobs")
    def jobs_list():
        rows = [{"id": j.id, "kind": j.kind, "status": j.status, "position": active_before(j) if j.status == "queued" else 0}
                for j in sorted(JOBS.values(), key=lambda j: j.created, reverse=True)[:20]]
        return {"jobs": rows}

    @app.get("/api/jobs/{job_id}")
    def job_state(job_id: str):
        j = JOBS.get(job_id)
        if j:
            return {"id": j.id, "kind": j.kind, "status": j.status, "result": j.result, "message": j.error, "events": len(j.events),
                    "position": active_before(j) if j.status == "queued" else 0}
        rec = stored_job(job_id)
        if not rec: raise HTTPException(404, "Unknown job")
        return {**rec, "events": 0, "position": 0}

    @app.post("/api/jobs/{job_id}/cancel")
    def job_cancel(job_id: str):
        return {"status": cancel_job(get_job(job_id))}

    @app.get("/api/jobs/{job_id}/events")
    def job_events(job_id: str, after: int = 0):
        j = JOBS.get(job_id)
        if not j:                                   # finished before an API restart: replay just the outcome
            rec = stored_job(job_id)
            if not rec: raise HTTPException(404, "Unknown job")
            ev = {"type": "done", "result": rec.get("result")} if rec.get("status") == "done" else {"type": "error", "message": rec.get("message") or "Job failed"}
            return StreamingResponse(iter([f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"]), media_type="text/event-stream")

        def stream():
            i = max(0, after)
            while True:
                with j.cond:
                    while i >= len(j.events) and j.status not in FINAL:
                        j.cond.wait(timeout=15)
                        if i >= len(j.events) and j.status not in FINAL:
                            yield ": keep-alive\n\n"
                    batch, i = j.events[i:], len(j.events)
                    finished = j.status in FINAL and not batch
                for ev in batch:
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                if finished: return
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/metrics")
    def metrics():
        path = os.path.join(E.HOME, "logs", "jobs.jsonl")
        rows = []
        try:
            for line in open(path, encoding="utf-8"):
                try: rows.append(json.loads(line))
                except ValueError: pass
        except OSError: pass
        by_kind = defaultdict(lambda: {"jobs": 0, "failed": 0, "seconds": 0.0})
        badges, models = defaultdict(int), defaultdict(int)
        for r in rows:
            k = by_kind[r["kind"]]; k["jobs"] += 1; k["seconds"] += r.get("seconds", 0)
            if r["status"] != "done": k["failed"] += 1
            for b in r.get("badges", []): badges[b] += 1
            for m in r.get("models", []): models[m] += 1
        return {"jobs": len(rows), "by_kind": {k: {**v, "avg_seconds": round(v["seconds"] / v["jobs"], 2)} for k, v in by_kind.items()},
                "badges": dict(badges), "models": dict(models)}

    # ---------- voices ----------
    @app.get("/api/voices")
    def voices():
        names = E.list_voices()
        # consent: true when the voice was created with the "I own this voice / have permission" confirmation (older voices: false)
        return {"voices": names, "consent": {n: bool(E.voice_meta(n).get("consent")) for n in names}}

    @app.get("/api/voices/{name}")
    def voice(name: str):
        safe_id(name)
        if name not in E.list_voices(): raise HTTPException(404, "No such voice")
        txt = open(f"{E.VOICES}/{name}/ref.txt", encoding="utf-8").read().strip() if os.path.exists(f"{E.VOICES}/{name}/ref.txt") else ""
        meta = E.voice_meta(name)
        return {"name": name, "text": txt, "quality": E.analyze_reference(f"{E.VOICES}/{name}/ref.wav"), "audio": f"/api/voices/{name}/audio",
                "consent": bool(meta.get("consent")), "consent_at": meta.get("consent_at")}

    @app.get("/api/voices/{name}/audio")
    def voice_audio(name: str):
        safe_id(name); p = f"{E.VOICES}/{name}/ref.wav"
        if not os.path.exists(p): raise HTTPException(404, "No such voice")
        return FileResponse(p, media_type="audio/wav")

    @app.post("/api/reference/analyze")
    def analyze(file: UploadFile = File(...)):
        folder = tmp_folder()
        try: return {"report": E.analyze_reference(save_upload(file, folder))}
        finally: shutil.rmtree(folder, ignore_errors=True)

    @app.post("/api/voices")
    def create_voice(name: str = Form(...), language: str = Form("Urdu"), ref_text: str = Form(""), denoise: bool = Form(True),
                     consent: bool = Form(False), file: UploadFile = File(...)):
        require_consent(consent)
        if language not in E.LANG: raise HTTPException(400, "language must be Urdu or English")
        if not E.safe_name(name): raise HTTPException(400, "Give the voice a name")
        folder = tmp_folder(); path = save_upload(file, folder)

        def run(job):
            try:
                msg = E.save_voice(name, path, ref_text, language, denoise); E.record_consent(name)
                return {"message": msg, "voices": E.list_voices()}
            finally: shutil.rmtree(folder, ignore_errors=True)
        return {"job_id": submit("save_voice", run).id}

    # ---------- studio ----------
    @app.post("/api/generate")
    def generate(b: GenerateBody):
        safe_id(b.voice, "voice"); check_choices(b.model, b.adapter); check_text(b.text, lang=lang_code(b.language))
        q = resolve_choice(b.quality)

        def run(job):
            wav, _, _, _ = E.studio_generate(b.voice, None, "", b.text, b.language, b.adapter, q, b.denoise, b.speed, b.pause_scale,
                                             b.model, b.fallback, progress=progress_cb(job), advanced=b.adv())
            return render_payload(wav)
        return {"job_id": submit("generate", run).id}

    @app.post("/api/multi")
    def multi(b: MultiBody):
        q = resolve_choice(b.quality)
        check_choices(b.model, b.adapter)
        check_text(b.text, *[l.text for l in (b.lines or [])], lang=lang_code(b.language))
        names = b.voices if b.mode == "simultaneous" else [l.voice for l in b.lines]
        have = set(E.list_voices())
        for n in names:
            safe_id(n, "voice")
            if n not in have: raise HTTPException(400, f"Unknown voice: {n}")
        common = dict(language=b.language, adapter=b.adapter, quality=q, denoise=b.denoise, speed=b.speed, pause_scale=b.pause_scale,
                      model=b.model, fallback=b.fallback, advanced=b.adv())

        def run(job):
            if b.mode == "simultaneous":
                res = E.multi_simultaneous(b.voices, b.text, mix=b.mix, progress=progress_cb(job), **common)
            else:
                res = E.multi_consecutive([l.model_dump() for l in b.lines], gap=b.gap, progress=progress_cb(job), **common)
            return multi_payload(res)
        return {"job_id": submit("multi", run).id}

    @app.get("/api/multi/{stamp}/{name}")
    def multi_file(stamp: str, name: str):
        safe_id(stamp, "id")
        if not E.MULTI_FILE_RE.fullmatch(name): raise HTTPException(404, "No such file")
        p = os.path.join(E.multi_dir(stamp), name)
        if not os.path.isfile(p): raise HTTPException(404, "No such file")
        ext = name.rsplit(".", 1)[1]
        mime = {"wav": "audio/wav", "mp3": "audio/mpeg", "srt": "text/plain; charset=utf-8", "txt": "text/plain; charset=utf-8",
                "zip": "application/zip"}[ext]
        return FileResponse(p, media_type=mime, filename=name if ext not in ("wav", "mp3") else None)

    @app.post("/api/retake")
    def retake(b: RetakeBody):
        chunks = SESSIONS.get(CURRENT_SID.get(), {}).get("chunks")
        if not chunks: raise HTTPException(409, "Generate something first")
        if b.index > len(chunks): raise HTTPException(400, "No such part")
        check_text(b.text, lang=SESSIONS.get(CURRENT_SID.get(), {}).get("lang"))

        def run(job):
            wav, _, _, _ = E.studio_retake(str(b.index), b.text, progress=progress_cb(job))
            return render_payload(wav)
        return {"job_id": submit("retake", run).id}

    @app.get("/api/session")
    def session():
        st = SESSIONS.get(CURRENT_SID.get(), {})
        return {"parts": parts_payload(st), "stamp": st.get("stamp")}

    @app.get("/api/session/parts/{index}/audio")
    def part_audio(index: int):
        chunks = SESSIONS.get(CURRENT_SID.get(), {}).get("chunks") or []
        if not 1 <= index <= len(chunks): raise HTTPException(404, "No such part")
        import io, wave
        import numpy as np
        pcm = E.to_int16(chunks[index - 1]["wav"])
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(E.SR)); w.writeframes(np.asarray(pcm).tobytes())
        data = disclosure.tag_wav_bytes(buf.getvalue(), SESSIONS.get(CURRENT_SID.get(), {}).get("voice_name"))
        return StreamingResponse(io.BytesIO(data), media_type="audio/wav")

    @app.post("/api/batch")
    def batch(b: BatchBody):
        safe_id(b.voice, "voice"); check_choices(b.model, b.adapter); check_text(b.scripts, lang=lang_code(b.language))
        q = resolve_choice(b.quality)

        def run(job):
            zpath, summary = E.batch_render(b.scripts, None, b.voice, None, "", b.language, b.adapter, q, b.denoise, b.speed,
                                            b.pause_scale, b.model, b.fallback, progress=progress_cb(job), advanced=b.adv())
            return {"zip": f"/api/downloads/{os.path.basename(zpath)}", "summary": summary}
        return {"job_id": submit("batch", run).id}

    # ---------- live streaming (text → voice, speech → voice) ----------
    @app.post("/api/live")
    def live(b: LiveBody):
        safe_id(b.voice, "voice"); check_choices(b.model, b.adapter); check_text(b.text, lang=lang_code(b.language))

        def run(job):
            n = 0
            for sr_audio in E.live_tts(b.voice, None, "", b.text, b.language, b.adapter, b.denoise, b.fast, b.model):
                job.check(); pcm_event(job, sr_audio); n += 1
            return {"chunks": n}
        return {"job_id": submit("live", run).id}

    @app.post("/api/live/speak")
    def speak(voice: str = Form(...), in_lang: str = Form("Auto"), out_mode: str = Form("Same language"), adapter: str = Form(E.BASE_ONLY),
              model: str = Form(E.AUTO), fast: bool = Form(True), denoise: bool = Form(True), file: UploadFile = File(...)):
        safe_id(voice, "voice"); check_choices(model, adapter)
        if in_lang not in ("Auto", "Urdu", "English"): raise HTTPException(400, "in_lang must be Auto, Urdu or English")
        folder = tmp_folder(); path = save_upload(file, folder)

        def run(job):
            try:
                heard = ""
                for md, chunk in E.speak_to_clone(path, voice, None, "", in_lang, out_mode, adapter, denoise, fast, model):
                    if md != heard:
                        heard = md
                        # the transcript is checked before anything is synthesised (the first item carries no audio)
                        ensure_allowed(heard_text(md), lang="en" if out_mode.startswith("English") else None)
                        job.emit("heard", text=md)
                    job.check()
                    if chunk is not None: pcm_event(job, chunk)
                return {"heard": heard}
            finally: shutil.rmtree(folder, ignore_errors=True)
        return {"job_id": submit("speak", run).id}

    # ---------- datasets + training ----------
    @app.get("/api/datasets")
    def datasets(): return {"datasets": E.list_datasets()}

    @app.post("/api/datasets/prepare")
    def prepare(name: str = Form(...), language: str = Form("Urdu"), denoise: bool = Form(True), min_len: float = Form(3.0),
                max_len: float = Form(15.0), consent: bool = Form(False), files: list[UploadFile] = File(...)):
        require_consent(consent)          # preparing a dataset also saves a voice reference to the library
        if language not in E.LANG: raise HTTPException(400, "language must be Urdu or English")
        if not E.safe_name(name): raise HTTPException(400, "Give the voice a name")
        folder = tmp_folder(); paths = [save_upload(f, folder) for f in files]

        def run(job):
            try:
                summary, rows = "", []
                for log, summary, rows in E.prepare_dataset(name, language, paths, denoise, min_len, max_len):
                    job.emit("log", text=log)
                E.record_consent(name)
                return {"summary": summary, "clips": [{"id": r[0], "sec": r[1], "text": r[2]} for r in rows], "name": E.safe_name(name)}
            finally: shutil.rmtree(folder, ignore_errors=True)
        return {"job_id": submit("prepare", run).id}

    @app.get("/api/datasets/{name}/clips")
    def clips(name: str):
        safe_id(name)
        rows, summary = E.load_dataset_table(name)
        return {"summary": summary, "clips": [{"id": r[0], "sec": r[1], "text": r[2]} for r in rows]}

    @app.put("/api/datasets/{name}/clips")
    def save_clips(name: str, fixes: list[ClipFix]):
        safe_id(name)
        try: return {"message": E.save_transcript_fixes(name, [[f.id, 0, f.text] for f in fixes])}
        except ValueError as e: raise HTTPException(400, str(e))

    @app.post("/api/train")
    def train(b: TrainBody):
        safe_id(b.name)
        if not E.load_entries(E.safe_name(b.name)): raise HTTPException(400, "Prepare a dataset with this name first")

        def run(job):
            last = 0.0
            for log, df, status_text in E.train_voice(b.name, b.steps, b.lora_r, b.lora_alpha, b.lora_dropout, b.targets, b.lr,
                                                      b.batch_tokens, b.grad_acc, b.warmup, b.save_every, b.resume, b.patience):
                if time.time() - last < 0.5 and not status_text.startswith("Done"): continue
                last = time.time()
                job.emit("train", status=status_text, log=log, points=df.values.tolist() if len(df) else [])
            return {"message": "Training finished"}
        return {"job_id": submit("train", run).id}

    @app.get("/api/datasets/{name}/flags")
    def dataset_flags(name: str):
        safe_id(name); return E.dataset_flags(name)

    @app.get("/api/train/estimate")
    def train_estimate(name: str, steps: int = 1500):
        safe_id(name); return E.training_estimate(name, steps)

    @app.get("/api/adapters/{name}")
    def adapter_info(name: str):
        safe_id(name)
        try: return E.adapter_info(name)
        except ValueError as e: raise HTTPException(404, str(e))

    @app.get("/api/adapters/{name}/zip")
    def adapter_zip(name: str):
        safe_id(name)
        try: return FileResponse(E.export_adapter_zip(name), media_type="application/zip", filename=f"{E.safe_name(name)}-adapter.zip")
        except ValueError as e: raise HTTPException(404, str(e))

    @app.delete("/api/adapters/{name}")
    def adapter_delete(name: str):
        safe_id(name)
        try: return {"message": E.delete_adapter(name), "adapters": E.list_adapters()}
        except ValueError as e: raise HTTPException(404, str(e))

    @app.post("/api/train/stop")
    def stop(): return {"message": E.stop_training()}

    @app.post("/api/train/evaluate")
    def evaluate(b: EvalBody):
        safe_id(b.name)

        def run(job):
            md = ""
            for md in E.evaluate_checkpoints(b.name, b.n_sentences): job.emit("markdown", text=md)
            return {"markdown": md, "adapters": E.list_adapters()}
        return {"job_id": submit("evaluate", run).id}

    # ---------- measure: fixed-sentence evaluation + reference candidates ----------
    from . import evalset as EV

    @app.post("/api/eval")
    def eval_run(b: QualityEvalBody):
        safe_id(b.voice, "voice"); check_choices(b.model, b.adapter)
        if b.language not in E.LANG: raise HTTPException(400, "language must be Urdu or English")
        q = resolve_choice(b.quality)

        def run(job):
            rec = EV.run_eval(b.voice, b.language, b.adapter, b.model, q, b.fallback, b.label, b.limit, progress=progress_cb(job))
            return {"id": rec["id"], "summary": rec["summary"], "judges": rec["judges"], "model": rec["model"]}
        return {"job_id": submit("eval", run).id}

    @app.get("/api/eval")
    def eval_list(): return {"runs": EV.list_evals()}

    @app.get("/api/eval/{run_id}")
    def eval_get(run_id: str):
        try: return EV.load_eval(run_id)
        except ValueError as e: raise HTTPException(404, str(e))

    @app.post("/api/eval/compare")
    def eval_compare(b: CompareEvalBody):
        try: return EV.compare_evals(b.a, b.b)
        except ValueError as e: raise HTTPException(400, str(e))

    @app.get("/api/voices/{name}/candidates")
    def candidates(name: str):
        safe_id(name, "voice"); return {"candidates": EV.list_candidates(name)}

    @app.post("/api/voices/{name}/candidates")
    def candidate_add(name: str, language: str = Form("Urdu"), text: str = Form(""), consent: bool = Form(False),
                      file: UploadFile = File(...)):
        require_consent(consent)          # a candidate can become the voice's reference (apply), so it is a voice clip too
        safe_id(name, "voice")
        if language not in E.LANG: raise HTTPException(400, "language must be Urdu or English")
        folder = tmp_folder(); path = save_upload(file, folder)

        def run(job):
            try: return {"id": EV.add_candidate(name, path, text, language), "candidates": EV.list_candidates(name)}
            finally: shutil.rmtree(folder, ignore_errors=True)
        return {"job_id": submit("candidate", run).id}

    @app.post("/api/voices/{name}/candidates/score")
    def candidates_score(name: str, b: ScoreCandidatesBody):
        safe_id(name, "voice")
        return {"job_id": submit("score_candidates", lambda job: EV.score_candidates(name, b.language, b.n_sentences, progress=progress_cb(job))).id}

    @app.post("/api/voices/{name}/candidates/{cid}/apply")
    def candidate_apply(name: str, cid: str):
        safe_id(name, "voice"); safe_id(cid, "candidate")
        try: msg = EV.apply_candidate(name, cid)
        except ValueError as e: raise HTTPException(400, str(e))
        E.record_consent(name)        # the new reference was uploaded with consent (candidates require it): record it afresh
        return {"message": msg}

    # ---------- v2 modules: assistant (RAG), export + effects, captures + profiles + agent speak ----------
    # Registered BEFORE the history routes below, because /api/history/{stamp}/export must win over /api/history/{stamp}/{ext}.
    ctx = types.SimpleNamespace(E=E, submit=submit, progress_cb=progress_cb, tmp_folder=tmp_folder, save_upload=save_upload, safe_id=safe_id,
                                sessions=lambda: SESSIONS, current_sid=CURRENT_SID.get, JobCancelled=JobCancelled,
                                history_path=lambda stamp, ext: f"{E.HISTORY}/{stamp}.{ext}")
    for mod in (rag, routes_audio, routes_captures): mod.register(app, ctx)

    @app.get("/api/tools")
    def llm_tools():
        """Function-calling manifest (OpenAI shape) for any LLM — the same tools the MCP server offers."""
        from . import toolspec
        return {"tools": toolspec.TOOLS}

    @app.post("/api/models/unload")
    def unload_models():
        """Free GPU/CPU memory without deleting downloads; the next job reloads what it needs."""
        def run(job):
            E.free_models(); return {"message": "Models unloaded — the next job loads them again."}
        return {"job_id": submit("unload", run).id}

    # ---------- history + downloads ----------
    @app.get("/api/history")
    def history():
        out = []
        for stamp in E.list_history()[:200]:
            try: meta = json.load(open(f"{E.HISTORY}/{stamp}.json", encoding="utf-8"))
            except (OSError, ValueError): continue
            out.append({"stamp": stamp, "title": meta.get("title", ""), "language": meta.get("language"), "duration": meta.get("duration"),
                        "voice": meta.get("voice"), "adapter": meta.get("adapter"), "models": meta.get("models", []),
                        "sentences": meta.get("sentences", []), "files": history_files(stamp)})
        return {"items": out}

    @app.get("/api/history/{stamp}/{ext}")
    def history_file(stamp: str, ext: str):
        safe_id(stamp, "id")
        if ext not in ("wav", "mp3", "srt"): raise HTTPException(404, "Unknown file type")
        p = f"{E.HISTORY}/{stamp}.{ext}"
        if not os.path.exists(p): raise HTTPException(404, "No such file")
        return FileResponse(p, media_type={"wav": "audio/wav", "mp3": "audio/mpeg", "srt": "text/plain; charset=utf-8"}[ext],
                            filename=f"{stamp}.{ext}" if ext != "wav" else None)

    @app.get("/api/downloads/{name}")
    def download(name: str):
        if not re.match(r"^batch-[\w\-]+\.zip$", name): raise HTTPException(404, "No such file")
        p = f"{E.HISTORY}/{name}"
        if not os.path.exists(p): raise HTTPException(404, "No such file")
        return FileResponse(p, media_type="application/zip", filename=name)

    # ---------- pronunciation ----------
    @app.get("/api/pronunciation")
    def pron(): return {"rules": E.pron_to_text(E.load_pron())}

    @app.put("/api/pronunciation")
    def save_pron(b: PronBody): return {"message": E.save_pron(b.rules)}

    @app.get("/api/pronunciation/preview")
    def pron_preview(text: str, language: str = "Urdu"):
        if language not in E.LANG: raise HTTPException(400, "language must be Urdu or English")
        return {"spoken": E.prepare_text(text[:5000], E.LANG[language])}

    return app


app = create_app()
