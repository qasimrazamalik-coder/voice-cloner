"""Captures, transcription, voice bundles and agent speech (contract section B2). Wired in by ``register(app, ctx)``."""
import json, os, re, shutil, threading
from urllib.parse import quote

from fastapi import File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import captures as C
from .guardrails import check_text, require_consent
from . import profiles as P

CLIENT_RE = re.compile(r"^[\w\-.]{1,60}$")
MAX_BINDINGS = 100
LANGS = ("Auto", "Urdu", "English")
BINDINGS_LOCK = threading.Lock()


class CapturePatch(BaseModel):
    text: str | None = Field(None, max_length=C.MAX_TEXT)
    title: str | None = Field(None, max_length=C.MAX_TITLE)
    favorite: bool | None = None


class RetranscribeBody(BaseModel):
    language: str = "Auto"


class PromoteBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    language: str = Field("Urdu", pattern="^(Urdu|English)$")
    denoise: bool = True
    consent: bool = False          # must be true: "I own this voice or have the speaker's permission"


class SpeakBody(BaseModel):
    text: str = Field(..., min_length=1, max_length=20000)
    voice: str = ""
    client: str = ""
    language: str = Field("Urdu", pattern="^(Urdu|English)$")
    quality: str = "Final"
    speed: float = Field(1.0, ge=0.5, le=1.5)
    format: str = Field("wav", pattern="^(wav|mp3)$")


class BindingBody(BaseModel):
    client: str
    voice: str


def register(app, ctx):
    E = ctx.E

    def fail(e):
        """CaptureError / ProfileError → HTTP error with the plain message."""
        if isinstance(e, (C.CaptureNotFound, P.VoiceNotFound)): return HTTPException(404, str(e))
        if isinstance(e, P.VoiceExists): return HTTPException(409, str(e))
        return HTTPException(400, str(e))

    def cap_id(cid):
        ctx.safe_id(cid, "capture id")
        if not C.valid_id(cid): raise HTTPException(400, "Invalid capture id")
        return cid

    def asr_language(language):
        if language not in LANGS: raise HTTPException(400, "language must be Auto, Urdu or English")
        return None if language == "Auto" else E.LANG[language]

    def language_name(requested, detected):
        if requested != "Auto": return requested
        by_code = {v: k for k, v in E.LANG.items()}
        return by_code.get(detected) or detected or "Auto"

    def transcribe_file(wav_path, requested, job):
        wav, sr = C.read_wav(wav_path)
        job.check()
        segs, detected = E.transcribe_segments(wav, sr, asr_language(requested))
        segments = [{"start": round(float(s[0]), 2), "end": round(float(s[1]), 2), "text": str(s[2]).strip()} for s in segs]
        return " ".join(s["text"] for s in segments).strip(), segments, language_name(requested, detected)

    # ---------- transcription ----------
    @app.post("/api/transcribe")
    def transcribe(file: UploadFile = File(...), language: str = Form("Auto"), save: bool = Form(False), source: str = Form("upload")):
        asr_language(language)
        if source not in C.SOURCES: raise HTTPException(400, f"source must be one of {', '.join(C.SOURCES)}")
        folder = ctx.tmp_folder()
        try:
            upload = ctx.save_upload(file, folder)
            wav_path = os.path.join(folder, "audio.wav")
            # decoded here, not in the job, so a bad file is refused at once with a clear message instead of waiting in the GPU queue
            duration = C.normalise(upload, wav_path)
        except C.CaptureError as e:
            shutil.rmtree(folder, ignore_errors=True); raise fail(e)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True); raise

        def run(job):
            try:
                cb = ctx.progress_cb(job)
                cb(0.05, "Reading audio…")
                text, segments, lang = transcribe_file(wav_path, language, job)
                cb(0.9, "Transcribed")
                out = {"text": text, "segments": segments, "language": lang, "duration": duration}
                if save:
                    out["id"] = C.create(wav_path, source=source, language=lang, text=text, segments=segments)["id"]
                cb(1.0, "Done")
                return out
            finally:
                shutil.rmtree(folder, ignore_errors=True)
        try: return {"job_id": ctx.submit("transcribe", run).id}
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True); raise

    # ---------- captures ----------
    @app.get("/api/captures")
    def list_captures(): return {"items": C.list_all()}

    @app.get("/api/captures/{cid}")
    def get_capture(cid: str):
        try: rec = C.get(cap_id(cid))
        except C.CaptureError as e: raise fail(e)
        return {**rec, "audio": f"/api/captures/{cid}/audio"}

    @app.put("/api/captures/{cid}")
    def put_capture(cid: str, b: CapturePatch):
        try: rec = C.update(cap_id(cid), b.text, b.title, b.favorite)
        except C.CaptureError as e: raise fail(e)
        return {**rec, "audio": f"/api/captures/{cid}/audio"}

    @app.delete("/api/captures/{cid}")
    def delete_capture(cid: str):
        try: C.delete(cap_id(cid))
        except C.CaptureError as e: raise fail(e)
        return {"ok": True}

    @app.get("/api/captures/{cid}/audio")
    def capture_audio(cid: str):
        try: return FileResponse(C.audio_path(cap_id(cid)), media_type="audio/wav")
        except C.CaptureError as e: raise fail(e)

    @app.post("/api/captures/{cid}/retranscribe")
    def retranscribe(cid: str, b: RetranscribeBody):
        cap_id(cid); asr_language(b.language)
        try: path = C.audio_path(cid)
        except C.CaptureError as e: raise fail(e)

        def run(job):
            ctx.progress_cb(job)(0.05, "Transcribing…")
            text, segments, lang = transcribe_file(path, b.language, job)
            rec = C.set_transcript(cid, text, segments, lang)
            return {"id": cid, "text": rec["text"], "segments": rec["segments"], "language": rec["language"], "duration": rec["duration"]}
        return {"job_id": ctx.submit("retranscribe", run).id}

    @app.post("/api/captures/{cid}/promote")
    def promote(cid: str, b: PromoteBody):
        require_consent(b.consent)
        cap_id(cid)
        if not E.safe_name(b.name): raise HTTPException(400, "Give the voice a name")
        try: rec = C.get(cid); path = C.audio_path(cid)
        except C.CaptureError as e: raise fail(e)
        transcript = (rec.get("text") or "").strip()
        if not transcript:
            raise HTTPException(400, "This capture has no transcript yet. Edit the text first (or transcribe it), then promote it to a voice.")

        def run(job):
            ctx.progress_cb(job)(0.1, "Saving voice…")
            msg = E.save_voice(b.name, path, transcript, b.language, b.denoise); E.record_consent(b.name)
            return {"message": msg, "voices": E.list_voices()}
        return {"job_id": ctx.submit("save_voice", run).id}

    # ---------- voice bundles ----------
    @app.get("/api/voices/{name}/export")
    def export_voice(name: str):
        ctx.safe_id(name)
        try: data = P.export_voice_zip(name)
        except P.ProfileError as e: raise fail(e)
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "voice"
        disp = f'attachment; filename="voice-{ascii_name}.zip"; filename*=UTF-8\'\'{quote("voice-" + name + ".zip")}'
        return Response(data, media_type="application/zip", headers={"Content-Disposition": disp})

    @app.post("/api/voices/import")
    def import_voice(file: UploadFile = File(...), overwrite: bool = Form(False), consent: bool = Form(False)):
        require_consent(consent)
        folder = ctx.tmp_folder()
        try:
            path = ctx.save_upload(file, folder)
            hint = os.path.splitext(os.path.basename(file.filename or ""))[0]
            hint = re.sub(r"^voice-", "", hint)
            name = P.import_voice_zip(path, overwrite=overwrite, name_hint=hint)
            E.record_consent(name)
            return {"name": name, "voices": E.list_voices()}
        except P.ProfileError as e: raise fail(e)
        finally: shutil.rmtree(folder, ignore_errors=True)

    # ---------- bindings ----------
    def bindings_path(): return os.path.join(E.HOME, "bindings.json")

    def load_bindings():
        try:
            data = json.load(open(bindings_path(), encoding="utf-8"))
            return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}
        except (OSError, ValueError): return {}

    def save_bindings(data):
        tmp = bindings_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, bindings_path())

    @app.get("/api/bindings")
    def get_bindings(): return {"bindings": load_bindings()}

    @app.put("/api/bindings")
    def put_binding(b: BindingBody):
        if not CLIENT_RE.match(b.client): raise HTTPException(400, "client must be 1-60 letters, digits, dash, dot or underscore")
        ctx.safe_id(b.voice, "voice")
        if b.voice not in E.list_voices(): raise HTTPException(404, "No such voice")
        with BINDINGS_LOCK:
            data = load_bindings()
            if b.client not in data and len(data) >= MAX_BINDINGS: raise HTTPException(400, f"Too many bindings (limit {MAX_BINDINGS}). Remove one first.")
            data[b.client] = b.voice; save_bindings(data)
        return {"bindings": data}

    @app.delete("/api/bindings/{client}")
    def delete_binding(client: str):
        if not CLIENT_RE.match(client): raise HTTPException(400, "Invalid client")
        with BINDINGS_LOCK:
            data = load_bindings()
            if client not in data: raise HTTPException(404, "No binding for that client")
            del data[client]; save_bindings(data)
        return {"bindings": data}

    # ---------- agent speech ----------
    def resolve_speak_voice(b):
        voices = E.list_voices()
        if b.voice:
            ctx.safe_id(b.voice, "voice")
            if b.voice not in voices: raise HTTPException(404, f"No voice named “{b.voice}”")
            return b.voice
        if not voices: raise HTTPException(409, "No voices yet. Create or import a voice first.")
        if b.client:
            if not CLIENT_RE.match(b.client): raise HTTPException(400, "Invalid client")
            bound = load_bindings().get(b.client)
            if bound in voices: return bound
        return voices[0]

    def quality_choice(q):
        found = next((k for k in E.QUALITY if k.lower().startswith((q or "").lower())), None)
        if not found: raise HTTPException(400, f"quality must be one of {[k.split(' ')[0] for k in E.QUALITY]}")
        return found

    def parts_payload():
        state = E.S
        spans = state.get("spans") or []
        return [{"index": i + 1, "text": c["text"], "spoken": c["spoken"], "sim": c["sim"], "err": c["err"],
                 "badge": E.badge(c["sim"], c["err"]), "model": c.get("model", E.MODEL_ID), "heard": c.get("heard"),
                 "start": round(spans[i][0], 2) if i < len(spans) else None, "end": round(spans[i][1], 2) if i < len(spans) else None}
                for i, c in enumerate(state.get("chunks", []))]

    @app.post("/api/speak")
    def speak(b: SpeakBody):
        check_text(b.text, lang=E.LANG.get(b.language))
        voice = resolve_speak_voice(b)
        q = quality_choice(b.quality)

        def run(job):
            wav, _, _, _ = E.studio_generate(voice, None, "", b.text, b.language, E.BASE_ONLY, q, True, b.speed, 1.0,
                                             E.AUTO, True, progress=ctx.progress_cb(job))
            stamp = os.path.splitext(os.path.basename(wav))[0]
            files = {ext: f"/api/history/{stamp}/{ext}" for ext in ("wav", "mp3", "srt") if os.path.exists(ctx.history_path(stamp, ext))}
            return {"stamp": stamp, "parts": parts_payload(), "files": files, "bound_voice": voice, "audio": files.get(b.format)}
        return {"job_id": ctx.submit("speak", run).id}
