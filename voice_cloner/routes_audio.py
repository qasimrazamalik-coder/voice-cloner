"""HTTP routes for audio export, effects and zip bundles (contract section B1). ``register(app, ctx)`` plugs them in.

NOTE for the integrator: ``/api/history/{stamp}/export`` and ``/bundle`` look like ``/api/history/{stamp}/{ext}``, so call
``routes_audio.register`` *before* the generic ``history_file`` route is declared (Starlette matches in order).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
import urllib.parse
from typing import Any, List, Optional

from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from . import audiotools as AT

MAX_EFFECTS_JSON = 16 * 1024
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"", "0", "false", "no", "off"}


class ApplyBody(BaseModel):
    stamp: str
    preset: Optional[str] = None
    chain: Optional[List[Any]] = None
    label: Optional[str] = None


class PresetBody(BaseModel):
    name: str
    chain: List[Any]


def _flag(value, name):
    v = str(value if value is not None else "").strip().lower()
    if v in _TRUE: return True
    if v in _FALSE: return False
    raise HTTPException(400, f"'{name}' must be true or false.")


def _content_disposition(title, stamp, ext, suffix=""):
    """attachment header with an ASCII fallback plus an RFC 5987 ``filename*`` for non-ASCII (Urdu) titles."""
    title = re.sub(r"[\x00-\x1f\x7f\\/:*?\"<>|]+", " ", title or "")
    title = re.sub(r"\s+", " ", title).strip(" .")
    pretty = f"{title[:80].strip()}{suffix}".strip() or stamp
    ascii_name = AT.ascii_slug(pretty, 80, default=f"audio-{stamp}")
    if not re.search(r"[A-Za-z0-9]", pretty):                   # e.g. an all-Urdu title: ASCII fallback is just the stamp
        ascii_name = f"audio-{stamp}"
    full = f"{pretty}.{ext}"
    return (f'attachment; filename="{ascii_name}.{ext}"; '
            f"filename*=UTF-8''{urllib.parse.quote(full, safe='')}")


def register(app, ctx):
    E = ctx.E

    def entry(stamp):
        ctx.safe_id(stamp, "id")
        try:
            return AT.load_entry(E.HISTORY, stamp)
        except FileNotFoundError:
            raise HTTPException(404, "No such recording in your history.")

    def parse_chain(raw, what="effects"):
        try:
            return AT.normalize_chain(raw)
        except ValueError as e:
            raise HTTPException(400, str(e))

    def resolve_chain(preset, effects_json):
        chain = []
        if preset:
            try: chain += AT.get_preset_chain(E.HOME, preset)
            except KeyError: raise HTTPException(400, f"Unknown preset '{preset}'.")
        if effects_json:
            if len(effects_json) > MAX_EFFECTS_JSON:
                raise HTTPException(400, f"The effects chain is too large (limit {MAX_EFFECTS_JSON // 1024} KB).")
            try: raw = json.loads(effects_json)
            except ValueError: raise HTTPException(400, "The 'effects' value is not valid JSON.")
            chain += parse_chain(raw)
        return parse_chain(chain)

    def fmt_or_400(fmt_id):
        try: return AT.get_format(fmt_id)
        except ValueError as e: raise HTTPException(400, str(e))

    def need_ffmpeg(fmt):
        if fmt["id"] != "wav" and not AT.ffmpeg_available():
            raise HTTPException(503, f"{fmt['label']} export needs ffmpeg, which is not installed on the server. "
                                     "Install ffmpeg or download WAV instead.")

    def history_spans(stamp, meta):
        if AT.valid_spans(meta.get("spans")): return None          # build_bundle reads them from the entry itself
        try:
            for st in ctx.sessions().values():
                if isinstance(st, dict) and st.get("stamp") == stamp and st.get("spans"):
                    return [list(s) for s in st["spans"]]
        except Exception:
            pass
        return None

    # ---------- catalogue ----------
    @app.get("/api/export/formats")
    def export_formats():
        return {"formats": AT.FORMATS, "sample_rates": AT.SAMPLE_RATES, "bit_depths": sorted(AT.BIT_DEPTHS),
                "presets": AT.list_presets(E.HOME), "effects": AT.EFFECTS, "effect_labels": AT.EFFECT_LABELS,
                "ffmpeg": AT.ffmpeg_available(), "preview_seconds": AT.PREVIEW_SECONDS}

    # ---------- export one entry ----------
    @app.get("/api/history/{stamp}/export")
    def export(stamp: str, format: str = "wav", sample_rate: Optional[str] = None, normalize: str = "false",
               preset: Optional[str] = None, effects: Optional[str] = None, preview: str = "false", bit_depth: int = 16):
        wav, meta = entry(stamp)
        fmt = fmt_or_400(format)
        try: sr_out = AT.check_sample_rate(sample_rate)
        except ValueError as e: raise HTTPException(400, str(e))
        if bit_depth not in AT.BIT_DEPTHS: raise HTTPException(400, "bit_depth must be 16, 24 or 32.")
        norm, prev = _flag(normalize, "normalize"), _flag(preview, "preview")
        chain = resolve_chain(preset, effects)
        need_ffmpeg(fmt)
        try:
            audio, sr = AT.read_wav(wav)
            if chain: audio = AT.apply_chain(audio, sr, chain)
            if prev: audio = AT.fade_out(audio[:int(AT.PREVIEW_SECONDS * sr)], sr)
        except ValueError as e:
            raise HTTPException(400, str(e))
        tmp = tempfile.mkdtemp(prefix="vc_exp_")
        try:
            out = AT.encode_file(audio, sr, fmt["id"], os.path.join(tmp, f"export.{fmt['ext']}"), sample_rate=sr_out,
                                 normalize=norm, metadata={"title": meta.get("title"), "voice": meta.get("voice"),
                                                           "language": meta.get("language")}, bit_depth=bit_depth)
        except AT.FFmpegMissing as e:
            shutil.rmtree(tmp, ignore_errors=True); raise HTTPException(503, str(e))
        except ValueError as e:
            shutil.rmtree(tmp, ignore_errors=True); raise HTTPException(400, str(e))
        except AT.EncodeError as e:
            shutil.rmtree(tmp, ignore_errors=True); raise HTTPException(500, str(e))
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True); raise
        headers = {"Cache-Control": "no-store", "X-Sample-Rate": str(out["sample_rate"])}
        if not prev:
            suffix = f" - {preset}" if preset else (" - effects" if chain else "")
            headers["Content-Disposition"] = _content_disposition(meta.get("title"), stamp, fmt["ext"], suffix)
        return FileResponse(out["path"], media_type=fmt["mime"], headers=headers,
                            background=BackgroundTask(shutil.rmtree, tmp, True))

    # ---------- zip bundle ----------
    @app.get("/api/history/{stamp}/bundle")
    def bundle(stamp: str, formats: str = "wav", stems: str = "false", srt: str = "true",
               sample_rate: Optional[str] = None, normalize: str = "false"):
        wav, meta = entry(stamp)
        ids = []
        for f in [x for x in formats.split(",") if x.strip()] or ["wav"]:
            f = fmt_or_400(f)
            need_ffmpeg(f)
            if f["id"] not in ids: ids.append(f["id"])
        if len(ids) > len(AT.FORMATS): raise HTTPException(400, "Too many formats.")
        try: sr_out = AT.check_sample_rate(sample_rate)
        except ValueError as e: raise HTTPException(400, str(e))
        tmp = tempfile.mkdtemp(prefix="vc_zip_")
        try:
            zpath = AT.build_bundle(stamp, ids, _flag(stems, "stems"), _flag(srt, "srt"), history_dir=E.HISTORY,
                                    spans=history_spans(stamp, meta), sample_rate=sr_out,
                                    normalize=_flag(normalize, "normalize"), tmp_dir=tmp)
        except AT.FFmpegMissing as e:
            shutil.rmtree(tmp, ignore_errors=True); raise HTTPException(503, str(e))
        except ValueError as e:
            shutil.rmtree(tmp, ignore_errors=True); raise HTTPException(400, str(e))
        except AT.EncodeError as e:
            shutil.rmtree(tmp, ignore_errors=True); raise HTTPException(500, str(e))
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True); raise
        return FileResponse(zpath, media_type="application/zip", headers={
            "Cache-Control": "no-store",
            "Content-Disposition": _content_disposition(meta.get("title"), stamp, "zip", " - bundle")},
            background=BackgroundTask(shutil.rmtree, tmp, True))

    # ---------- apply effects → new history entry ----------
    @app.post("/api/effects/apply")
    def effects_apply(b: ApplyBody):
        wav, meta = entry(b.stamp)
        if b.preset is not None and not b.preset.strip(): b.preset = None
        if not b.preset and not b.chain:
            raise HTTPException(400, "Choose a preset or add at least one effect.")
        if b.chain is not None and len(json.dumps(b.chain, default=str)) > MAX_EFFECTS_JSON:
            raise HTTPException(400, f"The effects chain is too large (limit {MAX_EFFECTS_JSON // 1024} KB).")
        chain = []
        if b.preset:
            try: chain += AT.get_preset_chain(E.HOME, b.preset)
            except KeyError: raise HTTPException(400, f"Unknown preset '{b.preset}'.")
        chain = parse_chain(chain + (b.chain or []))
        if not chain: raise HTTPException(400, "Choose a preset or add at least one effect.")
        try:
            audio, sr = AT.read_wav(wav)
            out = AT.apply_chain(audio, sr, chain)
        except ValueError as e:
            raise HTTPException(400, str(e))
        stamp = E.new_stamp()
        for _ in range(100):
            if not any(os.path.exists(f"{E.HISTORY}/{stamp}.{x}") for x in ("wav", "json")): break
            time.sleep(0.002); stamp = E.new_stamp()
        label = AT._clean_text(b.label, 40) or (b.preset or "").strip() or "Effects"
        new_meta = dict(meta)
        new_meta.update(parent=b.stamp, effects=chain, preset=(b.preset or None), duration=round(len(out) / sr, 1),
                        title=f"{meta.get('title') or b.stamp} — {label}"[:120])
        new_meta.pop("created", None)
        info = {"title": new_meta["title"], "voice": meta.get("voice"), "language": meta.get("language")}
        written = []
        try:
            wav_path = f"{E.HISTORY}/{stamp}.wav"
            AT.write_wav(wav_path, out, sr, "PCM_24", info); written.append(wav_path)
            files = {"wav": f"/api/history/{stamp}/wav"}
            if AT.ffmpeg_available():
                mp3_path = f"{E.HISTORY}/{stamp}.mp3"
                try:
                    AT.encode_file(out, sr, "mp3", mp3_path, metadata=info); written.append(mp3_path)
                    files["mp3"] = f"/api/history/{stamp}/mp3"
                except (AT.EncodeError, AT.FFmpegMissing, ValueError):
                    if os.path.exists(mp3_path): os.unlink(mp3_path)
            src_srt = f"{E.HISTORY}/{b.stamp}.srt"
            if os.path.isfile(src_srt):
                dst = f"{E.HISTORY}/{stamp}.srt"; shutil.copyfile(src_srt, dst); written.append(dst)
                files["srt"] = f"/api/history/{stamp}/srt"
            tmp_json = f"{E.HISTORY}/.{stamp}.json.tmp"
            with open(tmp_json, "w", encoding="utf-8") as fh: json.dump(new_meta, fh, ensure_ascii=False)
            os.replace(tmp_json, f"{E.HISTORY}/{stamp}.json")      # written last: the entry appears in history only when complete
        except BaseException:
            for p in written + [f"{E.HISTORY}/.{stamp}.json.tmp"]:
                try: os.unlink(p)
                except OSError: pass
            raise
        return {"stamp": stamp, "files": files, "title": new_meta["title"], "duration": new_meta["duration"],
                "parent": b.stamp, "effects": chain}

    # ---------- custom presets ----------
    @app.post("/api/effects/presets")
    def preset_save(b: PresetBody):
        try:
            saved = AT.save_preset(E.HOME, b.name, b.chain)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {**saved, "presets": AT.list_presets(E.HOME)}

    @app.delete("/api/effects/presets/{name}")
    def preset_delete(name: str):
        try:
            AT.delete_preset(E.HOME, name)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except KeyError:
            raise HTTPException(404, "No such custom preset.")
        return {"deleted": name, "presets": AT.list_presets(E.HOME)}
