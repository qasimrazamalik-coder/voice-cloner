"""AI disclosure: mark every WAV / MP3 the backend writes as AI-generated, without touching the audio samples.

WAV gets a RIFF ``LIST``/``INFO`` chunk (``ICMT`` comment + ``ISFT`` software); MP3 gets an ID3v2 tag (``COMM`` + ``TSSE``).
Pure standard library on purpose (no mutagen), so it works on every install and in the CPU test stubs.
Tagging is best effort: a file we cannot parse is left exactly as it was.
"""
import os, re, struct

from . import __version__


def comment(voice=None):
    v = re.sub(r"[\x00-\x1f\x7f]+", " ", str(voice or "")).strip()[:120]
    return f"AI-generated with Voice Cloner (voice: {v})" if v else "AI-generated with Voice Cloner"


def software(): return f"Voice Cloner {__version__}"


# ═════════════ WAV (RIFF LIST/INFO) ═════════════
def _chunks(data):
    """[(id, body)] of a RIFF/WAVE file, or None if it is not one we can safely rewrite."""
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE": return None
    pos, out = 12, []
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        if size == 0xFFFFFFFF or pos + 8 + size > len(data): return None      # streamed / truncated: leave it alone
        out.append((cid, data[pos + 8:pos + 8 + size]))
        pos += 8 + size + (size & 1)
    return out if any(c == b"data" for c, _ in out) else None


def _info_items(body):
    """Sub-chunks of a LIST/INFO body → [(id, payload)]."""
    items, pos = [], 4
    while pos + 8 <= len(body):
        cid, size = body[pos:pos + 4], struct.unpack("<I", body[pos + 4:pos + 8])[0]
        items.append((cid, body[pos + 8:pos + 8 + size])); pos += 8 + size + (size & 1)
    return items


def _zstr(text): return text.encode("utf-8", "replace") + b"\x00"


def tag_wav_bytes(data, voice=None):
    """WAV bytes with ICMT/ISFT set (other INFO fields kept). Returns ``data`` unchanged if it cannot be parsed."""
    chunks = _chunks(data)
    if chunks is None: return data
    kept_info, rest = [], []
    for cid, body in chunks:
        if cid == b"LIST" and body[:4] == b"INFO":
            kept_info += [(i, p) for i, p in _info_items(body) if i not in (b"ICMT", b"ISFT")]
        else:
            rest.append((cid, body))
    items = kept_info + [(b"ICMT", _zstr(comment(voice))), (b"ISFT", _zstr(software()))]
    info = b"INFO" + b"".join(i + struct.pack("<I", len(p)) + p + (b"\x00" if len(p) & 1 else b"") for i, p in items)
    out = b"".join(c + struct.pack("<I", len(b)) + b + (b"\x00" if len(b) & 1 else b"") for c, b in rest + [(b"LIST", info)])
    if len(out) + 4 > 0xFFFFFFFF: return data
    return b"RIFF" + struct.pack("<I", 4 + len(out)) + b"WAVE" + out


def read_wav_info(path_or_bytes):
    """{"ICMT": str, "ISFT": str, ...} from a WAV's LIST/INFO chunk (empty dict when there is none)."""
    data = open(path_or_bytes, "rb").read() if isinstance(path_or_bytes, (str, os.PathLike)) else path_or_bytes
    out = {}
    for cid, body in _chunks(data) or []:
        if cid == b"LIST" and body[:4] == b"INFO":
            for i, p in _info_items(body): out[i.decode("latin-1")] = p.rstrip(b"\x00").decode("utf-8", "replace")
    return out


# ═════════════ MP3 (ID3v2) ═════════════
def _syncsafe(n): return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def _unsyncsafe(b): return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _utf16(text): return b"\xff\xfe" + text.encode("utf-16-le")


def _frame(fid, payload, major):
    size = _syncsafe(len(payload)) if major == 4 else struct.pack(">I", len(payload))
    return fid + size + b"\x00\x00" + payload


def _is_comment_txxx(fid, payload):
    """TXXX:comment (ffmpeg writes the comment there for ID3v2.4): dropped so players show our COMM frame instead."""
    if fid != b"TXXX" or not payload: return False
    enc, rest = payload[:1], payload[1:]
    if enc in (b"\x01", b"\x02"):
        i = 0
        while True:
            i = rest.find(b"\x00\x00", i)
            if i < 0 or i % 2 == 0: break
            i += 1
        desc = rest[:i if i >= 0 else len(rest)].decode("utf-16" if enc == b"\x01" else "utf-16-be", "replace")
    else:
        desc = rest.split(b"\x00", 1)[0].decode("utf-8" if enc == b"\x03" else "latin-1", "replace")
    return desc.strip("\ufeff").strip().lower() == "comment"


def _old_frames(data):
    """(major version, raw frames to keep, bytes after the tag) for a file starting with an ID3v2.3/2.4 tag."""
    if len(data) < 10 or data[:3] != b"ID3": return 3, b"", data
    major, flags, size = data[3], data[5], _unsyncsafe(data[6:10])
    end = 10 + size + (10 if flags & 0x10 else 0)
    if major not in (3, 4) or flags & 0xC0:          # 2.2, unsynchronised or extended-header tags: replace them outright
        return 3, b"", data[end:]
    body, pos, keep = data[10:10 + size], 0, b""
    while pos + 10 <= len(body) and body[pos:pos + 1] != b"\x00":
        fid = body[pos:pos + 4]
        fsize = _unsyncsafe(body[pos + 4:pos + 8]) if major == 4 else struct.unpack(">I", body[pos + 4:pos + 8])[0]
        if pos + 10 + fsize > len(body): break
        if fid not in (b"COMM", b"TSSE") and not _is_comment_txxx(fid, body[pos + 10:pos + 10 + fsize]):
            keep += body[pos:pos + 10 + fsize]
        pos += 10 + fsize
    return major, keep, data[end:]


def tag_mp3_bytes(data, voice=None):
    """MP3 bytes with an ID3v2 COMM (comment) and TSSE (software) frame; other frames of an existing v2.3/2.4 tag are kept."""
    if not data: return data
    major, keep, audio = _old_frames(data)
    comm = b"\x01" + b"eng" + _utf16("") + b"\x00\x00" + _utf16(comment(voice))
    frames = keep + _frame(b"COMM", comm, major) + _frame(b"TSSE", b"\x01" + _utf16(software()), major)
    return b"ID3" + bytes([major, 0, 0]) + _syncsafe(len(frames)) + frames + audio


def read_id3(path_or_bytes):
    """{"COMM": str, "TSSE": str, ...} text of the frames in an MP3's leading ID3v2.3/2.4 tag."""
    data = open(path_or_bytes, "rb").read() if isinstance(path_or_bytes, (str, os.PathLike)) else path_or_bytes
    out = {}
    if len(data) < 10 or data[:3] != b"ID3" or data[3] not in (3, 4): return out
    major, body, pos = data[3], data[10:10 + _unsyncsafe(data[6:10])], 0
    while pos + 10 <= len(body) and body[pos:pos + 1] != b"\x00":
        fid = body[pos:pos + 4].decode("latin-1")
        fsize = _unsyncsafe(body[pos + 4:pos + 8]) if major == 4 else struct.unpack(">I", body[pos + 4:pos + 8])[0]
        p = body[pos + 10:pos + 10 + fsize]; pos += 10 + fsize
        enc, txt = p[:1], p[1:]
        if fid == "COMM": txt = txt[3:]
        dec = (lambda b: b.decode("utf-16", "replace")) if enc in (b"\x01", b"\x02") else (lambda b: b.decode("utf-8" if enc == b"\x03" else "latin-1", "replace"))
        if fid == "COMM":                                 # short description, terminator, then the text
            sep = b"\x00\x00" if enc in (b"\x01", b"\x02") else b"\x00"
            i = 0
            while True:
                i = txt.find(sep, i)
                if i < 0 or sep == b"\x00" or i % 2 == 0: break
                i += 1
            txt = txt[i + len(sep):] if i >= 0 else txt
        out[fid] = dec(txt).rstrip("\x00")
    return out


# ═════════════ files ═════════════
def tag_file(path, voice=None):
    """Tag a .wav / .mp3 file in place (atomic replace). Other extensions and unreadable files are left alone. Returns True if tagged."""
    ext = os.path.splitext(str(path))[1].lower()
    fn = {".wav": tag_wav_bytes, ".mp3": tag_mp3_bytes}.get(ext)
    if not fn or not os.path.isfile(path): return False
    try:
        data = open(path, "rb").read()
        new = fn(data, voice)
        if new is data: return False
        tmp = f"{path}.tag-tmp"
        with open(tmp, "wb") as fh: fh.write(new)
        os.replace(tmp, path)
        return True
    except OSError as e:
        print("⚠️ could not add the AI-generated tag to", os.path.basename(str(path)), "-", e)
        return False
