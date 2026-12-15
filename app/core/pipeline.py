"""One job = one uploaded audio/video file. Runs ASR (chosen recognisers), optional OCR, summaries and
comparisons, and saves everything under JOBS_DIR/<job id>/. Results are saved after every step, so the
interface can show transcripts while later steps are still running."""
import json
import math
import queue
import shutil
import threading
import time
import traceback
import uuid
import zipfile
from pathlib import Path

import config
from core import asr, compare, ocr, summarise

VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".ogv", ".flv"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac", ".opus"}
SCREEN_MODES = {
    "auto": "Auto: new screen lines only when the recogniser loops or is unsure (recommended, Phase 3 trend)",
    "off": "No screen text",
    "novel": "Always add new screen lines (hurt good transcripts in Phase 3)",
    "cleaned": "Always add cleaned screen text (paper's setting: helps weak transcripts, hurts good ones)",
}


def job_dir(job_id):
    return config.JOBS_DIR / job_id


def _write(path, obj):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=_json_default), encoding="utf-8")
    tmp.replace(path)


def _json_default(o):
    if isinstance(o, float) and math.isnan(o):
        return None
    if hasattr(o, "item"):
        return o.item()
    raise TypeError(type(o))


def _clean_nans(o):
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if isinstance(o, dict):
        return {k: _clean_nans(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean_nans(v) for v in o]
    return o


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def create_job(file_name, data, models, ocr_on=True, screen_mode="auto", reference=None, summariser=None):
    ext = Path(file_name).suffix.lower()
    if ext not in VIDEO_EXT | AUDIO_EXT:
        raise ValueError(f"Unsupported file type {ext}. Use a video ({', '.join(sorted(VIDEO_EXT))}) "
                         f"or audio ({', '.join(sorted(AUDIO_EXT))}) file.")
    bad = [m for m in models if m not in config.MODELS]
    if bad or not models:
        raise ValueError(f"Choose recognisers from {list(config.MODELS)}")
    if screen_mode not in SCREEN_MODES:
        raise ValueError(f"screen_mode must be one of {list(SCREEN_MODES)}")
    job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    d = job_dir(job_id)
    d.mkdir(parents=True)
    (d / f"input{ext}").write_bytes(data)
    is_video = ext in VIDEO_EXT
    meta = {"id": job_id, "file_name": file_name, "kind": "video" if is_video else "audio",
            "created": time.strftime("%Y-%m-%d %H:%M:%S"), "models": list(models),
            "ocr": bool(ocr_on and is_video), "screen_mode": screen_mode if (ocr_on and is_video) else "off",
            "reference": (reference or "").strip() or None, "summariser": summariser or config.SUMMARISER}
    _write(d / "meta.json", meta)
    set_status(job_id, state="queued", progress=0.0, step="Waiting in the queue")
    return job_id


def set_status(job_id, **kw):
    p = job_dir(job_id) / "status.json"
    st = read_json(p, {"log": []})
    if "step" in kw and kw["step"] != st.get("step"):
        st.setdefault("log", []).append(f"{time.strftime('%H:%M:%S')} {kw['step']}")
    st.update(kw, updated=time.strftime("%Y-%m-%d %H:%M:%S"))
    _write(p, st)


def list_jobs():
    out = []
    for d in sorted(config.JOBS_DIR.glob("*/meta.json"), reverse=True):
        meta = read_json(d)
        st = read_json(d.parent / "status.json", {})
        if meta:
            out.append({**{k: meta[k] for k in ("id", "file_name", "kind", "created", "models")},
                        "state": st.get("state"), "progress": st.get("progress"), "step": st.get("step")})
    return out


def delete_job(job_id):
    shutil.rmtree(job_dir(job_id), ignore_errors=True)


# --------------------------------------------------------------------------------------------- run
def run_job(job_id):
    d = job_dir(job_id)
    meta = read_json(d / "meta.json")
    src = next(d.glob("input.*"))
    res = {"id": job_id, "file_name": meta["file_name"], "kind": meta["kind"], "created": meta["created"],
           "options": {k: meta[k] for k in ("models", "ocr", "screen_mode", "summariser")},
           "summariser": summarise.backend_label(meta["summariser"]), "reference": meta["reference"],
           "models": {}, "summaries": [], "screen": None, "compare": {}}
    save = lambda: _write(d / "result.json", _clean_nans(res))
    n_models = len(meta["models"])
    total = n_models + (1 if meta["ocr"] else 0) + 1 + 0.3      # rough progress units

    set_status(job_id, state="running", progress=0.01, step="Extracting audio")
    wav = asr.extract_audio(src, d / "audio.wav")
    audio = asr.load_wav(wav)
    res["duration_sec"] = round(len(audio) / asr.SR, 1)
    clips = asr.vad_clips(audio)
    if not clips:
        raise RuntimeError("No speech found in this file (voice-activity detection returned no clips).")
    res["clips"] = [{"clip": i, "start": round(s / asr.SR, 2), "end": round(e / asr.SR, 2)} for i, (s, e) in enumerate(clips)]
    save()

    done_units = 0.0
    for k, key in enumerate(meta["models"]):
        cfg = config.MODELS[key]
        set_status(job_id, progress=done_units / total, step=f"Transcribing with {cfg['label']} ({k + 1}/{n_models})")
        entry = {"label": cfg["label"], "short": cfg["short"], "colour": cfg["colour"], "params": cfg["params"]}
        try:
            rows, stats = asr.transcribe(key, audio, clips, progress=lambda f, du=done_units: set_status(
                job_id, progress=(du + f) / total))
            text = " ".join(r["text"] for r in rows if r["text"])
            entry.update(rows=rows, stats=stats, text=text, script_mix=compare.script_mix(text))
        except Exception as e:                                   # one failing model must not stop the others
            entry["error"] = f"{type(e).__name__}: {e}"
        res["models"][key] = entry
        done_units += 1
        save()
    asr.unload_all()                                             # free the GPU for the summariser
    ok = {k: v for k, v in res["models"].items() if "error" not in v}
    if not ok:
        raise RuntimeError("Every recogniser failed: " + "; ".join(f"{k}: {v['error']}" for k, v in res["models"].items()))

    if meta["ocr"]:
        set_status(job_id, progress=done_units / total, step="Reading screen text (OCR)")
        try:
            lines = ocr.ocr_video(src, progress=lambda f, du=done_units: set_status(job_id, progress=(du + f) / total))
            cleaned, n_clean, log = ocr.clean_text_lines(lines)
            decisions = {}
            for r in log:
                decisions[r["decision"]] = decisions.get(r["decision"], 0) + 1
            res["screen"] = {"raw": ocr.raw_text(lines), "raw_lines": int(len(lines)), "cleaned": cleaned,
                             "cleaned_lines": n_clean, "decisions": decisions, "novel": {}, "dropped": {}}
            sources = dict(ok)
            for key, m in sources.items():
                novel, kept, dropped = ocr.novelty_filter(cleaned, m["text"])
                res["screen"]["novel"][key] = novel
                res["screen"]["dropped"][key] = dropped
            if meta["reference"]:
                novel, kept, dropped = ocr.novelty_filter(cleaned, meta["reference"])
                res["screen"]["novel"]["reference"] = novel
                res["screen"]["dropped"]["reference"] = dropped
        except Exception as e:
            res["screen"] = {"error": f"{type(e).__name__}: {e}"}
        done_units += 1
        save()

    # ---- summaries ----
    sources = [(k, v["label"], v["text"], v["stats"]["gate_open"]) for k, v in ok.items()]
    if meta["reference"]:
        sources.insert(0, ("reference", "Reference transcript", meta["reference"], False))
    jobs = []
    for key, label, text, gate in sources:
        jobs.append((key, label, text, "none", None, ""))
        scr = res["screen"] if res["screen"] and "error" not in res["screen"] else None
        mode = meta["screen_mode"]
        if scr and mode != "off":
            if mode == "cleaned" and scr["cleaned"]:
                jobs.append((key, label, text, "cleaned", scr["cleaned"], "always added (cleaned)"))
            elif mode in ("novel", "auto"):
                novel = scr["novel"].get(key, "")
                if mode == "auto" and not gate:
                    reason = "not added: recogniser confident (gate closed)" if key != "reference" else \
                        "not added: human transcript is never gated"
                    jobs.append((key, label, text, "skipped", None, reason))
                elif novel:
                    why = "added: low confidence or repetition loop (gate open)" if mode == "auto" else "always added (novelty-filtered)"
                    jobs.append((key, label, text, "novel", novel, why))
                else:
                    jobs.append((key, label, text, "skipped", None, "not added: every screen line is already in the transcript"))
    for i, (key, label, text, smode, screen, reason) in enumerate(jobs):
        set_status(job_id, progress=(done_units + i / max(1, len(jobs))) / total,
                   step=f"Summarising {label}" + (" + screen text" if screen else "") + f" ({i + 1}/{len(jobs)})")
        item = {"source": key, "source_label": label, "screen": smode, "screen_reason": reason}
        if smode == "skipped":
            res["summaries"].append({**item, "text": None, "words": 0})
            continue
        t0 = time.time()
        try:
            s = summarise.summarise(text, screen, backend=meta["summariser"])
            item.update(text=s, words=len(s.split()), seconds=round(time.time() - t0, 1))
        except Exception as e:
            item.update(text=None, words=0, error=f"{type(e).__name__}: {e}")
        res["summaries"].append(item)
        save()
    done_units += 1

    # ---- comparisons ----
    set_status(job_id, progress=done_units / total, step="Comparing")
    full = {k: v["text"] for k, v in ok.items()}
    plain = {s["source"]: s["text"] for s in res["summaries"] if s["screen"] == "none" and s["text"]}
    res["compare"] = {
        "disagreement": compare.pairwise_disagreement(full) if len(full) > 1 else {},
        "reference_metrics": compare.reference_metrics(meta["reference"], full) if meta["reference"] else None,
        "terms": compare.term_coverage(plain) if len(plain) > 1 else None,
        "similarity": compare.summary_similarity(plain) if len(plain) > 1 else {},
        "unique_words": [{"clip": i, "models": compare.mark_unique_words(
            {k: v["rows"][i]["text"] for k, v in ok.items()})} for i in range(len(clips))],
    }
    save()
    write_exports(job_id, res)
    set_status(job_id, state="done", progress=1.0, step="Finished")
    return res


def _srt_time(t):
    h, r = divmod(t, 3600)
    m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s % 1) * 1000)):03d}"


def write_exports(job_id, res):
    d = job_dir(job_id) / "exports"
    d.mkdir(exist_ok=True)
    for key, m in res["models"].items():
        if "error" in m:
            continue
        (d / f"transcript_{key}.txt").write_text(m["text"], encoding="utf-8")
        srt = [f"{i + 1}\n{_srt_time(r['start'])} --> {_srt_time(r['end'])}\n{r['text']}\n" for i, r in enumerate(m["rows"])]
        (d / f"transcript_{key}.srt").write_text("\n".join(srt), encoding="utf-8")
    md = [f"# Summaries: {res['file_name']}\n", f"Summariser: {res['summariser']}\n"]
    for s in res["summaries"]:
        tag = {"none": "", "cleaned": " + cleaned screen text", "novel": " + new screen text", "skipped": " + screen text"}[s["screen"]]
        md.append(f"## {s['source_label']}{tag}\n")
        md.append((s["text"] or f"_{s.get('error') or s['screen_reason']}_") + "\n")
    (d / "summaries.md").write_text("\n".join(md), encoding="utf-8")
    import csv
    with open(d / "clips.csv", "w", newline="", encoding="utf-8") as fh:
        keys = [k for k, m in res["models"].items() if "error" not in m]
        w = csv.writer(fh)
        w.writerow(["clip", "start", "end"] + sum([[f"{k} text", f"{k} avg_logprob", f"{k} loop"] for k in keys], []))
        for i, c in enumerate(res["clips"]):
            row = [c["clip"], c["start"], c["end"]]
            for k in keys:
                r = res["models"][k]["rows"][i]
                row += [r["text"], r["avg_logprob"], r["loop"]]
            w.writerow(row)
    if res.get("screen") and "cleaned" in res["screen"]:
        (d / "screen_text_cleaned.txt").write_text(res["screen"]["cleaned"], encoding="utf-8")
        (d / "screen_text_raw.txt").write_text(res["screen"]["raw"], encoding="utf-8")
    shutil.copy(job_dir(job_id) / "result.json", d / "result.json")
    with zipfile.ZipFile(job_dir(job_id) / "results.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.iterdir()):
            z.write(f, f.name)


# --------------------------------------------------------------------------------------------- worker
_q = queue.Queue()
_worker = [None]


def _loop():
    while True:
        job_id = _q.get()
        try:
            run_job(job_id)
        except Exception as e:
            set_status(job_id, state="error", step="Failed", error=f"{type(e).__name__}: {e}",
                       trace=traceback.format_exc()[-3000:])
        finally:
            _q.task_done()


def start_worker(resume=True):
    if _worker[0] is None or not _worker[0].is_alive():
        _worker[0] = threading.Thread(target=_loop, daemon=True)
        _worker[0].start()
        if not resume:
            return
        for j in list_jobs()[::-1]:                    # resume jobs left over from a restart
            if j["state"] in ("queued", "running"):
                set_status(j["id"], state="queued", step="Re-queued after a restart")
                _q.put(j["id"])


def enqueue(job_id):
    start_worker(resume=False)
    _q.put(job_id)


def queue_position(job_id):
    return list(_q.queue).index(job_id) + 1 if job_id in list(_q.queue) else 0
