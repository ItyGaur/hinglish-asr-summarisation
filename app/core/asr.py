"""Speech recognition with the paper's pipeline.

The audio is cut once into voice-activity clips of at most 15 s (Silero VAD, as in the paper) and every
recogniser transcribes the SAME clips. That makes the transcripts line up clip by clip in the interface.
Decoding: beam 5, temperature 0, language "hi", no conditioning on previous text.
"""
import gc
import subprocess
import time

import numpy as np

import config

SR = 16000
_loaded = {}            # at most one recogniser in memory at a time (fits a 15 GB T4 next to Qwen)


def extract_audio(src, dst):
    """Any audio/video file -> 16 kHz mono wav (needs ffmpeg)."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", str(SR), str(dst)],
                   check=True)
    return dst


def load_wav(path):
    import soundfile as sf
    audio, sr = sf.read(str(path), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    assert sr == SR, f"expected {SR} Hz audio, got {sr}"
    return audio


def vad_clips(audio):
    if config.FAKE:
        step = int(8 * SR)
        return [(s, min(len(audio), s + step)) for s in range(0, len(audio), step) if min(len(audio), s + step) - s > SR // 2]
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    ts = get_speech_timestamps(audio, VadOptions(max_speech_duration_s=config.VAD_MAX_CLIP_SEC))
    return [(int(t["start"]), int(t["end"])) for t in ts]


_cuda12_ready = False


def ensure_cuda_libs():
    """faster-whisper's engine (CTranslate2) is built for CUDA 12 + cuDNN 9. Newer Colab images ship a newer
    CUDA, so libcublas.so.12 is missing. Install the CUDA 12 libraries into a SEPARATE folder and pre-load them
    (the tested fix from the Phase 1 notebook)."""
    global _cuda12_ready
    if _cuda12_ready or config.DEVICE != "cuda":
        return
    import ctypes, glob, os, re, sys
    try:
        ctypes.CDLL("libcublas.so.12")
        ctypes.CDLL("libcudnn.so.9")
        _cuda12_ready = True
        return
    except OSError:
        pass
    side = os.environ.get("CUDA12_DIR", "/content/cuda12_libs" if os.path.exists("/content") else str(config.ROOT / ".cuda12_libs"))
    if not glob.glob(f"{side}/nvidia/cublas/lib/libcublas.so.12"):
        print("Installing CUDA 12 libraries for faster-whisper (~1-2 min, once) ...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--target", side, "--no-deps",
                        "nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*", "nvidia-cuda-runtime-cu12"], check=True)
    wanted = re.compile(r"(libcudart\.so\.12|libcublasLt\.so\.12|libcublas\.so\.12|libcudnn[a-z_]*\.so\.9)$")
    pending = [p for p in sorted(glob.glob(f"{side}/nvidia/*/lib/*.so.*")) if wanted.search(p)]
    while pending:                               # retry until dependency order works out
        failed = []
        for p in pending:
            try:
                ctypes.CDLL(p, mode=ctypes.RTLD_GLOBAL)
            except OSError:
                failed.append(p)
        if len(failed) == len(pending):
            break
        pending = failed
    ctypes.CDLL("libcublas.so.12")
    _cuda12_ready = True


def model_available(key):
    p = config.MODELS[key]["path"]
    if config.FAKE or p in ("small", "large-v3"):
        return True, ""
    import os
    if os.path.exists(f"{p}/model.bin"):
        return True, ""
    if key == "trelis":
        return False, f"Trelis is not converted yet: run `python scripts/prepare_models.py --trelis` (folder {p})"
    return False, f"Your fine-tuned model is missing: unzip whisper-small-hinglish-ct2.zip into {p}"


def get_model(key):
    if key in _loaded:
        return _loaded[key]
    unload_all()
    ok, why = model_available(key)
    if not ok:
        raise FileNotFoundError(why)
    ensure_cuda_libs()
    from faster_whisper import WhisperModel
    _loaded[key] = WhisperModel(config.MODELS[key]["path"], device=config.DEVICE, compute_type=config.COMPUTE_TYPE)
    return _loaded[key]


def unload_all():
    for k in list(_loaded):
        del _loaded[k]
    gc.collect()
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def transcribe(key, audio, clips, progress=None):
    """Returns per-clip rows and window-level confidence statistics."""
    cfg = config.MODELS[key]
    t0 = time.time()
    if config.FAKE:
        from core import fake
        rows = fake.transcribe(key, audio, clips)
    else:
        model = get_model(key)
        rows = []
        for i, (s, e) in enumerate(clips):
            segs, _ = model.transcribe(audio[s:e], task="transcribe", language="hi", beam_size=config.BEAM_SIZE,
                                       temperature=0.0, condition_on_previous_text=False, vad_filter=False,
                                       without_timestamps=cfg["without_timestamps"])
            segs = list(segs)
            text = " ".join(sg.text.strip() for sg in segs if sg.text.strip())
            lp = [sg.avg_logprob for sg in segs]
            cr = [sg.compression_ratio for sg in segs]
            rows.append({"clip": i, "start": round(s / SR, 2), "end": round(e / SR, 2), "text": text,
                         "avg_logprob": float(np.mean(lp)) if lp else float("nan"),
                         "compression_ratio": float(np.max(cr)) if cr else float("nan"),
                         "no_speech_prob": float(np.mean([sg.no_speech_prob for sg in segs])) if segs else float("nan")})
            if progress:
                progress((i + 1) / len(clips))
    for r in rows:
        r["low_confidence"] = bool(r["avg_logprob"] < config.GATE_LOGPROB)
        r["loop"] = bool(r["compression_ratio"] > config.GATE_COMPRESSION)
    lps = [r["avg_logprob"] for r in rows if r["avg_logprob"] == r["avg_logprob"]]
    crs = [r["compression_ratio"] for r in rows if r["compression_ratio"] == r["compression_ratio"]]
    stats = {"mean_avg_logprob": float(np.mean(lps)) if lps else float("nan"),
             "max_compression_ratio": float(np.max(crs)) if crs else float("nan"),
             "low_conf_clips": sum(r["low_confidence"] for r in rows), "loop_clips": sum(r["loop"] for r in rows),
             "runtime_sec": round(time.time() - t0, 1)}
    stats["gate_open"] = bool(stats["mean_avg_logprob"] < config.GATE_LOGPROB or
                              stats["max_compression_ratio"] > config.GATE_COMPRESSION)
    return rows, stats
