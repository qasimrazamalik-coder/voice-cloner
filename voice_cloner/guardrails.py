"""Responsible-use guardrails shared by the API routes and the Gradio app: the voice-cloning consent check and the
optional blocked-phrases list. ``check_text``/``require_consent`` raise HTTP errors (API); ``ensure_allowed``/``ensure_consent``
raise ``GuardrailError`` (a ValueError, shown as a toast in the Gradio app)."""
import logging, os, re, unicodedata

from fastapi import HTTPException

log = logging.getLogger("voice_cloner.api")

CONSENT_MESSAGE = ("Confirm you have the right to clone this voice: send consent=true, meaning \"I own this voice or have the "
                   "speaker's permission to clone it\".")
BLOCKED_MESSAGE = ("This text contains a phrase that is blocked on this backend (VOICE_CLONER_BLOCKED_PHRASES). "
                   "Change the text and try again.")
UNREADABLE_MESSAGE = ("The blocked-phrases list of this backend cannot be read (VOICE_CLONER_BLOCKED_PHRASES). "
                      "Generation is paused until the administrator fixes it.")


class GuardrailError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message); self.status = status


def ensure_consent(consent):
    if consent is not True: raise GuardrailError(CONSENT_MESSAGE)


def require_consent(consent):
    if consent is not True: raise HTTPException(400, CONSENT_MESSAGE)


_HARAKAT = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭ]")
_FOLD = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ه": "ہ", "ة": "ہ", "أ": "ا", "إ": "ا", "آ": "آ", "ۀ": "ہ"})


def normalise(text):
    """Comparison form: NFKC, case-folded, invisible format characters (Cf) removed, Arabic letters folded to their Urdu forms
    (as engine.norm_text does), harakat stripped, punctuation and symbols turned into spaces, spaces collapsed."""
    s = unicodedata.normalize("NFKC", str(text or "")).casefold()
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Cf")
    s = _HARAKAT.sub("", s).translate(_FOLD)
    s = "".join(" " if unicodedata.category(ch)[0] in "PSZC" else ch for ch in s)
    return " ".join(s.split())


_BLOCKLIST = {"path": None, "mtime": None, "phrases": []}


def blocked_phrases():
    """Normalised phrases from the file named by VOICE_CLONER_BLOCKED_PHRASES (one per line, # comments). [] when unset.
    Raises GuardrailError(status=503) when the file is set but unreadable (fail closed)."""
    path = os.environ.get("VOICE_CLONER_BLOCKED_PHRASES", "").strip()
    if not path: return []
    try:
        mtime = os.path.getmtime(path)
        if _BLOCKLIST["path"] != path or _BLOCKLIST["mtime"] != mtime:
            with open(path, encoding="utf-8", errors="replace") as fh:
                phrases = [normalise(l) for l in fh if l.strip() and not l.lstrip().startswith("#")]
            _BLOCKLIST.update(path=path, mtime=mtime, phrases=[p for p in phrases if p])
    except OSError:
        log.warning("VOICE_CLONER_BLOCKED_PHRASES points to a file that cannot be read; generation is refused until it is fixed")
        raise GuardrailError(UNREADABLE_MESSAGE, 503) from None
    return _BLOCKLIST["phrases"]


def ensure_allowed(*texts, lang=None):
    """GuardrailError if any text contains a blocked phrase — checked on the raw text and, when ``lang`` ("ur"/"en") is given,
    on what will actually be spoken (engine.prepare_text: pronunciation rules + numbers read out)."""
    phrases = blocked_phrases()
    if not phrases: return
    variants = [str(t or "") for t in texts if t]
    if lang:
        from . import engine as E
        for t in list(variants):
            try: variants.append(E.prepare_text(t, lang))
            except Exception as e: log.warning("blocklist: could not prepare text for checking: %s", e)
    for t in variants:
        norm = normalise(t)
        if any(p in norm for p in phrases): raise GuardrailError(BLOCKED_MESSAGE)


def check_text(*texts, lang=None):
    """HTTP form of ensure_allowed: 400 for a blocked phrase, 503 if the list cannot be read."""
    try: ensure_allowed(*texts, lang=lang)
    except GuardrailError as e: raise HTTPException(e.status, str(e)) from None
