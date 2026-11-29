"""Measure before you tune. A fixed set of sentences (numbers, dates, money, titles, mixed English, commas, a question) is
rendered with one configuration and scored; results are saved so two configurations can be compared number for number.

    python -m voice_cloner eval --voice NAME [--lang ur] [--model ...] [--adapter ...] [--label baseline]
    python -m voice_cloner eval --compare RUN_A RUN_B

The judges are Whisper (word error) and WavLM (voice match), the same ones the studio uses. If a judge is unavailable the
scores are empty and the report says so, because a comparison of nothing is not a comparison."""
import glob, json, os, re, shutil, time

from . import engine as E

SENTENCES = {
    "ur": [
        "آج موسم بہت خوشگوار ہے۔",
        "میرا نام علی ہے اور میں لاہور میں رہتا ہوں۔",
        "کل صبح 8:30 بجے ہماری ملاقات ہے۔",
        "براہِ کرم اپنا شناختی کارڈ نمبر درست طریقے سے لکھیں۔",
        "پاکستان کی آبادی تقریباً 24 کروڑ ہے۔",
        "اس کتاب کی قیمت Rs. 1,500 ہے۔",
        "ہم 15/03/2026 کو دوبارہ ملیں گے۔",
        "وہ ڈاکٹر کے پاس گیا، مگر دوا لینا بھول گیا۔",
        "کیا آپ مجھے بتا سکتے ہیں کہ سب سے قریبی بس اسٹاپ کہاں ہے؟",
        "زندگی میں کامیابی کے لیے محنت، ایمانداری اور صبر ضروری ہیں۔",
        "میں نے اپنا نیا Laptop اور Mobile آن لائن خریدا۔",
        "شکریہ، آپ کا دن اچھا گزرے۔",
    ],
    "en": [
        "The weather is lovely this morning.",
        "My name is Sara and I work in Islamabad.",
        "Please confirm your appointment before Friday.",
        "The total comes to $1,250 including delivery.",
        "We meet again on 15/03/2026 at 3:30.",
        "Dr. Khan said the results were better than expected, but he wants another test.",
        "Could you tell me where the nearest bus stop is?",
        "Success takes patience, honesty and a lot of hard work.",
        "About 45% of the audience watched until the end.",
        "She bought a new phone, a laptop and a pair of headphones.",
        "Thank you for waiting, and have a wonderful day.",
        "The quick brown fox jumps over the lazy dog.",
    ],
}


def evals_dir():
    d = os.path.join(E.HOME, "evals"); os.makedirs(d, exist_ok=True); return d


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def summarise(rows):
    badges = [r["badge"] for r in rows]
    return {"sentences": len(rows), "mean_sim": _mean([r["sim"] for r in rows]), "mean_err": _mean([r["err"] for r in rows]),
            "green": badges.count("🟢"), "yellow": badges.count("🟡"), "red": badges.count("🔴"), "unscored": badges.count("⚪"),
            "seconds": round(sum(r["seconds"] for r in rows), 1)}


def run_eval(voice, language="Urdu", adapter=E.BASE_ONLY, model=E.AUTO, quality="Final — best quality", fallback=True,
             label="", limit=None, progress=None):
    """Render the fixed sentences with ONE configuration. ``fallback`` switches the retry steps (more takes, split sentence) on or
    off; other models are not used, so the numbers describe the first model in the chain."""
    lang = E.LANG[language]; takes, steps = E.QUALITY[quality]
    chain = E.model_chain(model, lang, adapter, fallback)
    used = E.load_first(chain, adapter)
    ref_path, ref_txt, ref_wav, ref_sr, prompt_path = E.resolve_reference(voice, None, "", lang, True)
    v = E.build_voice(E.M["tts"], ref_path, ref_txt, prompt_path)
    ref_emb = E.speaker_embedding(ref_wav, ref_sr)
    sentences = SENTENCES[lang][: int(limit) if limit else None]
    rows = []
    for i, text in enumerate(sentences):
        if progress: progress(i / len(sentences), desc=f"Sentence {i + 1}/{len(sentences)}")
        spoken = E.prepare_text(text, lang, {})        # no personal pronunciation rules: results must be comparable between users
        t0 = time.time()
        fn = E.take_with_escalation if fallback and takes > 1 else E.best_take
        wav, sim, err = fn(spoken, v, lang, steps, 1.0, takes, ref_emb)
        rows.append({"text": text, "spoken": spoken, "sim": None if sim is None else round(sim, 4), "err": None if err is None else round(err, 4),
                     "badge": E.badge(sim, err), "heard": E.pop_heard(), "seconds": round(time.time() - t0, 2)})
    summary = summarise(rows)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_id = f"{stamp}-{E.safe_name(label or voice) or 'run'}"
    rec = {"id": run_id, "created": stamp, "label": label, "voice": voice, "language": language, "adapter": adapter, "model": used,
           "quality": quality, "fallback": fallback, "judges": summary["unscored"] < len(rows), "summary": summary, "rows": rows}
    json.dump(rec, open(os.path.join(evals_dir(), run_id + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if progress: progress(1.0, desc="Done")
    return rec


def list_evals():
    out = []
    for p in sorted(glob.glob(os.path.join(evals_dir(), "*.json")), reverse=True):
        try: r = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError): continue
        out.append({k: r[k] for k in ("id", "label", "voice", "language", "adapter", "model", "quality", "fallback", "summary")})
    return out


def load_eval(run_id):
    if not re.fullmatch(r"[\w\-]{1,100}", run_id or ""): raise ValueError("Invalid run id")
    try: return json.load(open(os.path.join(evals_dir(), run_id + ".json"), encoding="utf-8"))
    except OSError: raise ValueError(f"No evaluation run called {run_id}")


def compare_evals(a_id, b_id):
    """B against A. Lower word error is better, higher voice match is better, fewer 🔴 is better."""
    a, b = load_eval(a_id), load_eval(b_id)
    if a["language"] != b["language"]: raise ValueError("Those runs used different languages — compare like with like.")
    sa, sb = a["summary"], b["summary"]
    delta = lambda k: None if sa[k] is None or sb[k] is None else round(sb[k] - sa[k], 4)
    per = [{"text": ra["text"], "sim": [ra["sim"], rb["sim"]], "err": [ra["err"], rb["err"]], "badge": [ra["badge"], rb["badge"]]}
           for ra, rb in zip(a["rows"], b["rows"])]
    verdict = "unscored — a judge was unavailable"
    if delta("mean_err") is not None and delta("mean_sim") is not None:
        better = (delta("mean_err") < -0.005) + (delta("mean_sim") > 0.005) + (sb["red"] < sa["red"])
        worse = (delta("mean_err") > 0.005) + (delta("mean_sim") < -0.005) + (sb["red"] > sa["red"])
        verdict = "B is better" if better > worse else "A is better" if worse > better else "no clear difference"
    md = ("| | A | B | change |\n|---|---|---|---|\n"
          f"| run | {a['id']} | {b['id']} | |\n| model | {a['model']} | {b['model']} | |\n| adapter | {a['adapter']} | {b['adapter']} | |\n"
          f"| voice match | {sa['mean_sim']} | {sb['mean_sim']} | {delta('mean_sim')} |\n| word error | {sa['mean_err']} | {sb['mean_err']} | {delta('mean_err')} |\n"
          f"| 🔴 parts | {sa['red']} | {sb['red']} | {sb['red'] - sa['red']} |\n| seconds | {sa['seconds']} | {sb['seconds']} | {round(sb['seconds'] - sa['seconds'], 1)} |\n\n**{verdict}**")
    return {"a": a_id, "b": b_id, "verdict": verdict, "delta": {k: delta(k) for k in ("mean_sim", "mean_err", "seconds")}, "per_sentence": per, "markdown": md}


# ═════════ several reference clips per voice → keep whichever clones best ═════════
def candidates_dir(name): return f"{E.VOICES}/{E.safe_name(name)}/candidates"


def list_candidates(name):
    return sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(candidates_dir(name) + "/*.wav"))


def add_candidate(name, audio_path, text="", language="Urdu", denoise=True):
    name = E.safe_name(name)
    if name not in E.list_voices(): raise ValueError("No such voice.")
    lang = E.LANG[language]
    path, y, sr, auto = E.pick_reference(audio_path, lang, denoise)
    txt = (text or "").strip() or auto or E.transcribe(y, sr, lang)
    cid = f"cand-{int(time.time() * 1000) % 10**9}"
    os.makedirs(candidates_dir(name), exist_ok=True)
    shutil.copy(path, f"{candidates_dir(name)}/{cid}.wav")
    open(f"{candidates_dir(name)}/{cid}.txt", "w", encoding="utf-8").write(txt or "")
    return cid


def _read_candidate(name, cid):
    if cid == "current": d, stem = f"{E.VOICES}/{name}", "ref"
    else: d, stem = candidates_dir(name), cid
    txt = open(f"{d}/{stem}.txt", encoding="utf-8").read().strip() if os.path.exists(f"{d}/{stem}.txt") else None
    return f"{d}/{stem}.wav", txt or None


def score_candidates(name, language="Urdu", n_sentences=5, progress=None):
    """Render a few sentences with each candidate clip (and the current one), judge them against the *average* voice of
    all the clips, so no clip is favoured for being the reference. Ranked best first."""
    name = E.safe_name(name); lang = E.LANG[language]
    ids = ["current"] + list_candidates(name)
    if len(ids) < 2: raise ValueError("Add at least one candidate clip first.")
    E.load_first(E.model_chain(E.AUTO, lang, E.BASE_ONLY, False), E.BASE_ONLY)
    embs = {}
    for cid in ids:
        path, _ = _read_candidate(name, cid)
        y, sr = E.librosa.load(path, sr=24000, mono=True)
        embs[cid] = E.speaker_embedding(y, sr)
    have = [e for e in embs.values() if e is not None]
    centroid = None
    if have:
        centroid = sum(have) / len(have)
        centroid = centroid / (float(E.torch.dot(centroid, centroid)) ** 0.5 or 1.0)
    sentences = SENTENCES[lang][: int(n_sentences)]
    out = []
    for k, cid in enumerate(ids):
        path, txt = _read_candidate(name, cid)
        v = E.build_voice(E.M["tts"], path, txt, None, direct_fallback=True)
        scores, sims, errs = [], [], []
        for i, text in enumerate(sentences):
            if progress: progress((k + i / len(sentences)) / len(ids), desc=f"{cid}: sentence {i + 1}/{len(sentences)}")
            _, sim, err = E.best_take(E.prepare_text(text, lang, {}), v, lang, 32, 1.0, 2, centroid)
            E.pop_heard(); scores.append(E.take_score(sim, err)); sims.append(sim); errs.append(err)
        out.append({"id": cid, "score": round(sum(scores) / len(scores), 4), "mean_sim": _mean(sims), "mean_err": _mean(errs), "current": cid == "current"})
    out.sort(key=lambda r: -r["score"])
    judged = any(r["mean_sim"] is not None or r["mean_err"] is not None for r in out)
    return {"ranking": out, "judged": judged, "best": out[0]["id"] if judged else None,
            "note": "" if judged else "Whisper / WavLM were unavailable, so these clips could not be ranked."}


def apply_candidate(name, cid):
    """Make a candidate the voice's reference. The old reference is kept as a candidate, so this can be undone."""
    name = E.safe_name(name)
    if cid == "current": return "Already the current reference."
    if cid not in list_candidates(name): raise ValueError("No such candidate.")
    d = f"{E.VOICES}/{name}"
    old = f"cand-prev-{int(time.time()) % 10**8}"
    shutil.copy(f"{d}/ref.wav", f"{candidates_dir(name)}/{old}.wav")
    if os.path.exists(f"{d}/ref.txt"): shutil.copy(f"{d}/ref.txt", f"{candidates_dir(name)}/{old}.txt")
    path, txt = _read_candidate(name, cid)
    shutil.copy(path, f"{d}/ref.wav"); open(f"{d}/ref.txt", "w", encoding="utf-8").write(txt or "")
    if os.path.exists(f"{d}/prompt.pt"): os.remove(f"{d}/prompt.pt")                 # cached prompt belonged to the old clip
    try: (E.M["tts"] or E.get_tts(E.BASE_ONLY)).create_voice_clone_prompt(ref_audio=f"{d}/ref.wav", ref_text=txt or None).save(f"{d}/prompt.pt")
    except Exception as e: print("prompt cache skipped:", e)
    return f"✅ {cid} is now the reference for {name} (the previous one is kept as {old})."
