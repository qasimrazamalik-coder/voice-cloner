"""Voice Cloner HTTP API (FastAPI) — the backend for the Next.js studio in ``web/``.

    python -m voice_cloner api [--host 127.0.0.1] [--port 8000]

Everything that touches a model runs as a *job* on a single worker thread (one GPU job at a time, because the
engine keeps one loaded model and one studio session). A job streams events (progress, log, audio, result) that the
browser reads over Server-Sent Events: ``POST`` an action → get ``{"job_id"}`` → ``GET /api/jobs/{id}/events``.

This is a single-user, local tool: there is no login, so keep it on 127.0.0.1 unless you put your own auth in front.
"""
import base64, json, os, re, shutil, tempfile, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__
from . import engine as E

# ═════════════ jobs: one at a time, events streamed to the browser ═════════════
JOBS = {}
JOBS_LOCK = threading.Lock()
WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vc-gpu")
MAX_JOBS = 50


class Job:
    def __init__(self, kind):
        self.id, self.kind, self.status = uuid.uuid4().hex[:12], kind, "queued"
        self.events, self.cond, self.created = [], threading.Condition(), time.time()
        self.result = None

    def emit(self, type_, **data):
        with self.cond:
            self.events.append({"type": type_, **data}); self.cond.notify_all()

    def finish(self, status, **data):
        with self.cond:
            self.status = status; self.events.append({"type": "done" if status == "done" else "error", **data}); self.cond.notify_all()


def submit(kind, fn):
    """Queue ``fn(job)``; its return value becomes the job result. Exceptions become an ``error`` event."""
    job = Job(kind)
    with JOBS_LOCK:
        JOBS[job.id] = job
        for old in sorted(JOBS.values(), key=lambda j: j.created)[:-MAX_JOBS]:
            if old.status in ("done", "error"): JOBS.pop(old.id, None)

    def run():
        job.status = "running"
        try:
            job.result = fn(job)
            job.finish("done", result=job.result)
        except Exception as e:  # noqa: BLE001 — every failure must reach the browser as a message
            print("⚠️ job", job.kind, repr(e))
            job.finish("error", message=f"{type(e).__name__}: {e}")

    WORKER.submit(run)
    return job


def progress_cb(job):
    return lambda frac, desc="": job.emit("progress", frac=round(float(frac), 3), desc=desc)


def get_job(job_id):
    job = JOBS.get(job_id)
    if not job: raise HTTPException(404, "Unknown job")
    return job


# ═════════════ helpers ═════════════
SAFE_ID = re.compile(r"^[\w\-]{1,80}$")


def safe_id(value, what="name"):
    if not value or not SAFE_ID.match(value): raise HTTPException(400, f"Invalid {what}")
    return value


def save_upload(upload: UploadFile, folder):
    ext = os.path.splitext(upload.filename or "")[1].lower()[:8] or ".bin"
    path = os.path.join(folder, uuid.uuid4().hex[:8] + ext)
    with open(path, "wb") as fh: shutil.copyfileobj(upload.file, fh)
    return path


def tmp_folder(): return tempfile.mkdtemp(prefix="vc_up_")


def resolve_choice(quality, style=None):
    q = next((k for k in E.QUALITY if k.lower().startswith(quality.lower())), None)
    if not q: raise HTTPException(400, f"quality must be one of {[k.split(' ')[0] for k in E.QUALITY]}")
    return q


def pcm_event(job, sr_audio):
    sr, pcm = sr_audio
    job.emit("audio", sr=int(sr), pcm=base64.b64encode(pcm.tobytes()).decode())


def parts_payload():
    return [{"index": i + 1, "text": c["text"], "spoken": c["spoken"], "sim": c["sim"], "err": c["err"],
             "badge": E.badge(c["sim"], c["err"]), "model": c.get("model", E.MODEL_ID)}
            for i, c in enumerate(E.S.get("chunks", []))]


def render_payload(wav_path):
    stamp = os.path.splitext(os.path.basename(wav_path))[0]
    return {"stamp": stamp, "parts": parts_payload(), "files": history_files(stamp)}


def history_files(stamp):
    return {ext: f"/api/history/{stamp}/{ext}" for ext in ("wav", "mp3", "srt") if os.path.exists(f"{E.HISTORY}/{stamp}.{ext}")}


# ═════════════ request models ═════════════
class RenderSettings(BaseModel):
    voice: str
    language: str = Field("Urdu", pattern="^(Urdu|English)$")
    adapter: str = E.BASE_ONLY
    quality: str = "Final"
    speed: float = Field(1.0, ge=0.5, le=1.5)
    pause_scale: float = Field(1.0, ge=0.2, le=3.0)
    model: str = E.AUTO
    fallback: bool = True
    denoise: bool = True


class GenerateBody(RenderSettings):
    text: str = Field(..., min_length=1, max_length=20000)


class BatchBody(RenderSettings):
    scripts: str = Field(..., min_length=1, max_length=200000)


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


class EvalBody(BaseModel):
    name: str
    n_sentences: int = Field(4, ge=2, le=10)


class ClipFix(BaseModel):
    id: str
    text: str


class PronBody(BaseModel):
    rules: str = Field("", max_length=50000)


# ═════════════ app ═════════════
def create_app():
    app = FastAPI(title="Voice Cloner API", version=__version__)
    origins = [o.strip() for o in os.environ.get("VOICE_CLONER_CORS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    # ---------- meta ----------
    @app.get("/api/status")
    def status():
        return {"version": __version__, "gpu": E.gpu_status(), "languages": list(E.LANG),
                "models": [{"label": k, "id": v["id"], "langs": list(v["langs"])} for k, v in E.MODELS.items()], "auto": E.AUTO,
                "adapters": E.list_adapters(), "voices": E.list_voices(), "datasets": E.list_datasets(),
                "quality": [k for k in E.QUALITY], "styles": {k: {"speed": v[0], "pause": v[1]} for k, v in E.STYLE.items()},
                "train_presets": E.TRAIN_PRESETS, "base_adapter": E.BASE_ONLY,
                "busy": any(j.status in ("queued", "running") for j in JOBS.values())}

    @app.post("/api/selftest")
    def selftest():
        return {"job_id": submit("selftest", lambda job: E.self_test()).id}

    # ---------- jobs ----------
    @app.get("/api/jobs/{job_id}")
    def job_state(job_id: str):
        j = get_job(job_id)
        return {"id": j.id, "kind": j.kind, "status": j.status, "result": j.result, "events": len(j.events)}

    @app.get("/api/jobs/{job_id}/events")
    def job_events(job_id: str, after: int = 0):
        j = get_job(job_id)

        def stream():
            i = max(0, after)
            while True:
                with j.cond:
                    while i >= len(j.events) and j.status in ("queued", "running"):
                        j.cond.wait(timeout=15)
                        if i >= len(j.events) and j.status in ("queued", "running"):
                            yield ": keep-alive\n\n"
                    batch, i = j.events[i:], len(j.events)
                    finished = j.status in ("done", "error") and not batch
                for ev in batch:
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                if finished: return
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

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
                                             b.model, b.fallback, progress=progress_cb(job))
            return render_payload(wav)
        return {"job_id": submit("generate", run).id}

    @app.post("/api/retake")
    def retake(b: RetakeBody):
        if not E.S.get("chunks"): raise HTTPException(409, "Generate something first")
        if b.index > len(E.S["chunks"]): raise HTTPException(400, "No such part")

        def run(job):
            wav, _, _, _ = E.studio_retake(str(b.index), b.text, progress=progress_cb(job))
            return render_payload(wav)
        return {"job_id": submit("retake", run).id}

    @app.get("/api/session")
    def session():
        return {"parts": parts_payload(), "stamp": E.S.get("stamp")}

    @app.get("/api/session/parts/{index}/audio")
    def part_audio(index: int):
        chunks = E.S.get("chunks") or []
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
                                            b.pause_scale, b.model, b.fallback, progress=progress_cb(job))
            return {"zip": f"/api/downloads/{os.path.basename(zpath)}", "summary": summary}
        return {"job_id": submit("batch", run).id}

    # ---------- live streaming (text → voice, speech → voice) ----------
    @app.post("/api/live")
    def live(b: LiveBody):
        safe_id(b.voice, "voice")

        def run(job):
            n = 0
            for sr_audio in E.live_tts(b.voice, None, "", b.text, b.language, b.adapter, b.denoise, b.fast, b.model):
                pcm_event(job, sr_audio); n += 1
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
                                                      b.batch_tokens, b.grad_acc, b.warmup, b.save_every, b.resume):
                if time.time() - last < 0.5 and not status_text.startswith("Done"): continue
                last = time.time()
                job.emit("train", status=status_text, log=log, points=df.values.tolist() if len(df) else [])
            return {"message": "Training finished"}
        return {"job_id": submit("train", run).id}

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
