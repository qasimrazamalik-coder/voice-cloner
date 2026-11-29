"""Voice bundles: export a saved voice as a zip and import one safely.

A bundle holds ``ref.wav``, ``ref.txt``, ``voice.json`` and, when the voice has any, ``candidates/{id}.wav|txt``.
The cached ``prompt.pt`` is never exported or imported (it is a pickle, and it is rebuilt on first use).
Import treats the zip as hostile: a fixed list of allowed member names, size and count limits, no symlinks, a hash check."""
import hashlib, io, json, os, re, secrets, shutil, stat, tempfile, zipfile
from datetime import datetime, timezone

from . import __version__
from . import captures
from . import engine as E

SCHEMA = 1
MAX_UNCOMPRESSED = 120 * 1024 * 1024
MAX_MEMBERS = 40
MAX_TEXT_BYTES = 100 * 1024
MAX_JSON_BYTES = 64 * 1024
MAX_RATIO = 200                                     # compression ratio above this on a non-trivial member = zip bomb
ALLOWED = re.compile(r"^(ref\.wav|ref\.txt|voice\.json|candidates/[A-Za-z0-9_\-]{1,60}\.(wav|txt))$")


class ProfileError(ValueError):
    """A bundle problem the user can understand; the message is shown as is."""


class VoiceNotFound(ProfileError):
    pass


class VoiceExists(ProfileError):
    pass


def _sha256(data): return hashlib.sha256(data).hexdigest()


def _read(path):
    with open(path, "rb") as fh: return fh.read()


# ═════════════ export ═════════════
def export_voice_zip(name, language=None):
    """The voice as zip bytes."""
    name = E.safe_name(name)
    d = f"{E.VOICES}/{name}"
    if not name or not os.path.exists(f"{d}/ref.wav"): raise VoiceNotFound("No such voice.")
    ref = _read(f"{d}/ref.wav")
    txt = _read(f"{d}/ref.txt") if os.path.exists(f"{d}/ref.txt") else b""
    meta = {"schema": SCHEMA, "name": name, "created": datetime.fromtimestamp(os.path.getmtime(f"{d}/ref.wav"), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "app_version": __version__, "ref_sha256": _sha256(ref)}
    if language: meta["language"] = language
    members = [("ref.wav", ref), ("ref.txt", txt)]
    cdir = f"{d}/candidates"
    hashes = {}
    if os.path.isdir(cdir):
        for f in sorted(os.listdir(cdir)):
            stem, ext = os.path.splitext(f)
            if ext in (".wav", ".txt") and ALLOWED.fullmatch(f"candidates/{f}") and os.path.isfile(f"{cdir}/{f}"):
                data = _read(f"{cdir}/{f}"); members.append((f"candidates/{f}", data))
                if ext == ".wav": hashes[stem] = _sha256(data)
    if hashes: meta["candidates"] = hashes
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("voice.json", json.dumps(meta, indent=2, ensure_ascii=False))
        for n, data in members: z.writestr(n, data)
    return buf.getvalue()


# ═════════════ import ═════════════
def _validate_members(z):
    infos = z.infolist()
    if not infos: raise ProfileError("That zip file is empty.")
    if len(infos) > MAX_MEMBERS: raise ProfileError(f"That voice package has too many files (limit {MAX_MEMBERS}).")
    seen, total, files = set(), 0, {}
    for i in infos:
        n = i.filename
        if n == "candidates/" and i.is_dir(): continue
        if not ALLOWED.fullmatch(n): raise ProfileError(f"Unexpected file in the voice package: {n[:60]!r}. Only ref.wav, ref.txt, voice.json and candidates are allowed.")
        if n in seen: raise ProfileError("The voice package lists the same file twice.")
        seen.add(n)
        mode = i.external_attr >> 16
        if stat.S_IFMT(mode) not in (0, stat.S_IFREG):   # symlink, device, fifo… (writers that set no type bits are fine)
            raise ProfileError("The voice package contains a link or special file, which is not allowed.")
        if i.flag_bits & 0x1: raise ProfileError("The voice package is password-protected.")
        if i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED): raise ProfileError("The voice package uses an unsupported compression method.")
        if i.file_size > 1024 * 1024 and i.file_size > MAX_RATIO * max(i.compress_size, 1): raise ProfileError("The voice package looks like a zip bomb and was rejected.")
        total += i.file_size
        if total > MAX_UNCOMPRESSED: raise ProfileError(f"The voice package is too large when unpacked (limit {MAX_UNCOMPRESSED // 2**20} MB).")
        files[n] = i
    if "ref.wav" not in files: raise ProfileError("The voice package has no ref.wav.")
    return files


def _extract(z, info, dst, limit):
    """Stream one member to ``dst``, never writing more than ``limit`` bytes whatever the header claims."""
    got = 0
    with z.open(info) as src, open(dst, "wb") as out:
        while True:
            chunk = src.read(1 << 16)
            if not chunk: break
            got += len(chunk)
            if got > limit: raise ProfileError("The voice package is larger than it says and was rejected.")
            out.write(chunk)


def _text_ok(path, what):
    try: open(path, encoding="utf-8").read()
    except UnicodeDecodeError: raise ProfileError(f"{what} is not valid UTF-8 text.") from None


def import_voice_zip(path, overwrite=False, name_hint=None):
    """Validate and install a voice bundle → the final voice name. Refuses to replace an existing voice unless ``overwrite``."""
    try: z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError): raise ProfileError("That file is not a valid zip package.") from None
    with z:
        files = _validate_members(z)
        meta = {}
        if "voice.json" in files:
            if files["voice.json"].file_size > MAX_JSON_BYTES: raise ProfileError("voice.json is too large.")
            try: meta = json.loads(z.read("voice.json").decode("utf-8"))
            except (ValueError, UnicodeDecodeError): raise ProfileError("voice.json is not valid JSON.") from None
            if not isinstance(meta, dict): raise ProfileError("voice.json is not valid.")
            if not isinstance(meta.get("schema", SCHEMA), int) or meta.get("schema", SCHEMA) > SCHEMA:
                raise ProfileError("This voice package was made by a newer version of the app. Update the app to import it.")
        raw_name = meta.get("name") if isinstance(meta.get("name"), str) else (name_hint or "")
        name = E.safe_name(raw_name)[:60] or E.safe_name(name_hint or "")[:60] or "imported_voice"
        dest = f"{E.VOICES}/{name}"
        if os.path.exists(dest) and not overwrite:
            raise VoiceExists(f"A voice named “{name}” already exists. Turn on overwrite to replace it.")
        os.makedirs(E.VOICES, exist_ok=True)
        stage = tempfile.mkdtemp(prefix=".import-", dir=E.HOME)
        try:
            budget = MAX_UNCOMPRESSED
            for n, info in files.items():
                if n == "voice.json": continue
                target = os.path.join(stage, *n.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                _extract(z, info, target, min(budget, info.file_size)); budget -= os.path.getsize(target)
                if n.endswith(".txt"):
                    if os.path.getsize(target) > MAX_TEXT_BYTES: raise ProfileError(f"{n} is too large.")
                    _text_ok(target, n)
            want = meta.get("ref_sha256")
            if want is not None and (not isinstance(want, str) or want.lower() != _sha256(_read(os.path.join(stage, "ref.wav")))):
                raise ProfileError("ref.wav does not match the hash in voice.json. The package is damaged or was edited.")
            cand_hashes = meta.get("candidates") if isinstance(meta.get("candidates"), dict) else {}
            for n in files:
                if n.startswith("candidates/") and n.endswith(".wav"):
                    cid = n[len("candidates/"):-4]
                    h = cand_hashes.get(cid)
                    if h is not None and h != _sha256(_read(os.path.join(stage, *n.split("/")))):
                        raise ProfileError(f"Candidate clip {cid} does not match its hash in voice.json.")
                    try: captures.decode_pcm(os.path.join(stage, *n.split("/")))
                    except captures.CaptureError as e: raise ProfileError(f"Candidate clip {cid} cannot be read as audio: {e}") from None
            try: captures.decode_pcm(os.path.join(stage, "ref.wav"))
            except captures.CaptureError as e: raise ProfileError(f"ref.wav cannot be read as audio: {e}") from None
            if not os.path.exists(os.path.join(stage, "ref.txt")):
                open(os.path.join(stage, "ref.txt"), "w", encoding="utf-8").close()
            os.chmod(stage, 0o755)
            if os.path.exists(dest):
                if not overwrite: raise VoiceExists(f"A voice named “{name}” already exists. Turn on overwrite to replace it.")
                old = f"{dest}.old-{secrets.token_hex(3)}"
                os.replace(dest, old)
                try: os.replace(stage, dest)
                except Exception:
                    os.replace(old, dest); raise
                shutil.rmtree(old, ignore_errors=True)
            else:
                os.replace(stage, dest)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    return name
