"""Voice Cloner HTTP API (FastAPI) — the backend for the Next.js studio in ``web/``.

    python -m voice_cloner api [--host 127.0.0.1] [--port 8000]

Everything that touches a model runs as a *job* on a single worker thread (one GPU job at a time, because the
engine keeps one loaded model and one studio session). A job streams events (progress, log, audio, result) that the
browser reads over Server-Sent Events: ``POST`` an action → get ``{"job_id"}`` → ``GET /api/jobs/{id}/events``.

This is a single-user, local tool: there is no login, so keep it on 127.0.0.1 unless you put your own auth in front.
"""
import base64, ipaddress, contextvars, hmac, json, os, re, shutil, tempfile, threading, time, types, uuid
from urllib.parse import urlsplit
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from . import __version__
from . import engine as E
from . import rag, routes_audio, routes_captures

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


class JobCancelled(Exception):
    pass


class Job:
    def __init__(self, kind, sid="default"):
        self.id, self.kind, self.status, self.sid = uuid.uuid4().hex[:12], kind, "queued", sid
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
    """Queue ``fn(job)``; its return value becomes the job result. Exceptions become an ``error`` event."""
    job = Job(kind, CURRENT_SID.get())
    with JOBS_LOCK:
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


def tmp_folder(): return tempfile.mkdtemp(prefix="vc_up_")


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
    adapter: str = "Base model only"
    model: str = "Auto"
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


def create_app():
    app = FastAPI(title="Voice Cloner API", version=__version__)
    env_cors = os.environ.get("VOICE_CLONER_CORS")
    origins = [o.strip() for o in env_cors.split(",") if o.strip()] if env_cors is not None else default_origins()
    api_key = os.environ.get("VOICE_CLONER_API_KEY", "").strip()
    max_upload = int(float(os.environ.get("VOICE_CLONER_MAX_UPLOAD_MB", "300")) * 1024 * 1024)
    rate = int(os.environ.get("VOICE_CLONER_RATE", "120"))            # write requests per minute per client
    hits = defaultdict(deque)
    extra_hosts = {h.strip().lower() for h in os.environ.get("VOICE_CLONER_ALLOWED_HOSTS", "").split(",") if h.strip()}

    def host_ok(host):
        if host in ("localhost", "testserver") or host.endswith(".localhost") or host in extra_hosts: return True
        try: ipaddress.ip_address(host); return True          # a rebinding attack needs a hostname, never an IP literal
        except ValueError: return False

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if request.method != "OPTIONS" and path.startswith("/api/") and path != "/api/health":
            if not api_key:
                # No key: the only defences against a web page poking the local API are the Host and Origin checks.
                host = (request.headers.get("host") or "").rsplit("@", 1)[-1]
                host = (host[1:].split("]")[0] if host.startswith("[") else host.rsplit(":", 1)[0] if host.count(":") == 1 else host).lower()
                if not host_ok(host):
                    return JSONResponse({"detail": f"Host {host!r} is not allowed. Use localhost / an IP address, set VOICE_CLONER_API_KEY, "
                                                   "or list the name in VOICE_CLONER_ALLOWED_HOSTS."}, status_code=403)
                origin = request.headers.get("origin")
                if origin and request.method not in ("GET", "HEAD") and origin not in origins \
                        and urlsplit(origin).netloc.lower() != (request.headers.get("host") or "").lower():
                    return JSONResponse({"detail": "Cross-origin request refused. Add the site to VOICE_CLONER_CORS to allow it."}, status_code=403)
            if api_key:
                given = request.headers.get("x-api-key") or request.query_params.get("key") or ""
                if not hmac.compare_digest(given.encode(), api_key.encode()):
                    return JSONResponse({"detail": "API key missing or wrong"}, status_code=401)
            if request.method in ("POST", "PUT", "DELETE"):
                try: declared = int(request.headers.get("content-length") or 0)
                except ValueError: return JSONResponse({"detail": "Bad Content-Length"}, status_code=400)
                if declared > max_upload:
                    return JSONResponse({"detail": f"Upload too large (limit {max_upload // 2**20} MB)"}, status_code=413)
                q, now = hits[request.client.host if request.client else "?"], time.time()
                while q and now - q[0] > 60: q.popleft()
                if len(q) >= rate:
                    return JSONResponse({"detail": "Too many requests — slow down"}, status_code=429, headers={"Retry-After": "10"})
                q.append(now)
        sid = request.headers.get("x-session") or request.query_params.get("session") or "default"
        CURRENT_SID.set(sid if SAFE_ID.fullmatch(sid) else "default")
        return await call_next(request)

    # CORS goes on last so it is the outermost layer: even a 401/429 reaches the browser as a readable error.
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])
    # Outside CORS, so the PNA header is added to the preflight answer CORSMiddleware writes.
    app.add_middleware(PrivateNetworkAccess, origins=origins)

    @app.get("/api/health")
    def health(): return {"ok": True, "auth_required": bool(api_key), "version": __version__}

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
    def voices(): return {"voices": E.list_voices()}

    @app.get("/api/voices/{name}")
    def voice(name: str):
        safe_id(name)
        if name not in E.list_voices(): raise HTTPException(404, "No such voice")
        txt = open(f"{E.VOICES}/{name}/ref.txt", encoding="utf-8").read().strip() if os.path.exists(f"{E.VOICES}/{name}/ref.txt") else ""
        return {"name": name, "text": txt, "quality": E.analyze_reference(f"{E.VOICES}/{name}/ref.wav"), "audio": f"/api/voices/{name}/audio"}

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
                     file: UploadFile = File(...)):
        if language not in E.LANG: raise HTTPException(400, "language must be Urdu or English")
        if not E.safe_name(name): raise HTTPException(400, "Give the voice a name")
        folder = tmp_folder(); path = save_upload(file, folder)

        def run(job):
            try: return {"message": E.save_voice(name, path, ref_text, language, denoise), "voices": E.list_voices()}
            finally: shutil.rmtree(folder, ignore_errors=True)
        return {"job_id": submit("save_voice", run).id}

    # ---------- studio ----------
    @app.post("/api/generate")
    def generate(b: GenerateBody):
        safe_id(b.voice, "voice")
        q = resolve_choice(b.quality)

        def run(job):
            wav, _, _, _ = E.studio_generate(b.voice, None, "", b.text, b.language, b.adapter, q, b.denoise, b.speed, b.pause_scale,
                                             b.model, b.fallback, progress=progress_cb(job), advanced=b.adv())
            return render_payload(wav)
        return {"job_id": submit("generate", run).id}

    @app.post("/api/multi")
    def multi(b: MultiBody):
        q = resolve_choice(b.quality)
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
        return StreamingResponse(io.BytesIO(buf.getvalue()), media_type="audio/wav")

    @app.post("/api/batch")
    def batch(b: BatchBody):
        safe_id(b.voice, "voice")
        q = resolve_choice(b.quality)

        def run(job):
            zpath, summary = E.batch_render(b.scripts, None, b.voice, None, "", b.language, b.adapter, q, b.denoise, b.speed,
                                            b.pause_scale, b.model, b.fallback, progress=progress_cb(job), advanced=b.adv())
            return {"zip": f"/api/downloads/{os.path.basename(zpath)}", "summary": summary}
        return {"job_id": submit("batch", run).id}

    # ---------- live streaming (text → voice, speech → voice) ----------
    @app.post("/api/live")
    def live(b: LiveBody):
        safe_id(b.voice, "voice")

        def run(job):
            n = 0
            for sr_audio in E.live_tts(b.voice, None, "", b.text, b.language, b.adapter, b.denoise, b.fast, b.model):
                job.check(); pcm_event(job, sr_audio); n += 1
            return {"chunks": n}
        return {"job_id": submit("live", run).id}

    @app.post("/api/live/speak")
    def speak(voice: str = Form(...), in_lang: str = Form("Auto"), out_mode: str = Form("Same language"), adapter: str = Form(E.BASE_ONLY),
              model: str = Form(E.AUTO), fast: bool = Form(True), denoise: bool = Form(True), file: UploadFile = File(...)):
        safe_id(voice, "voice")
        if in_lang not in ("Auto", "Urdu", "English"): raise HTTPException(400, "in_lang must be Auto, Urdu or English")
        folder = tmp_folder(); path = save_upload(file, folder)

        def run(job):
            try:
                heard = ""
                for md, chunk in E.speak_to_clone(path, voice, None, "", in_lang, out_mode, adapter, denoise, fast, model):
                    if md != heard: heard = md; job.emit("heard", text=md)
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
                max_len: float = Form(15.0), files: list[UploadFile] = File(...)):
        if language not in E.LANG: raise HTTPException(400, "language must be Urdu or English")
        if not E.safe_name(name): raise HTTPException(400, "Give the voice a name")
        folder = tmp_folder(); paths = [save_upload(f, folder) for f in files]

        def run(job):
            try:
                summary, rows = "", []
                for log, summary, rows in E.prepare_dataset(name, language, paths, denoise, min_len, max_len):
                    job.emit("log", text=log)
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
        safe_id(b.voice, "voice")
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
    def candidate_add(name: str, language: str = Form("Urdu"), text: str = Form(""), file: UploadFile = File(...)):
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
        try: return {"message": EV.apply_candidate(name, cid)}
        except ValueError as e: raise HTTPException(400, str(e))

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
