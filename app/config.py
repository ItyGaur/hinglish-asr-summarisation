"""All settings come from environment variables, so the same code runs on Colab and on a laptop.

Most useful ones (defaults in brackets):
  JOBS_DIR            where uploads and results are kept                    [./jobs]
  OURS_MODEL_DIR      your fine-tuned whisper-small in faster-whisper format [./models/whisper-small-hinglish-ct2]
  TRELIS_MODEL_DIR    Trelis converted to faster-whisper format            [./models/trelis-ct2]
  DEVICE              cuda | cpu | auto                                     [auto]
  SUMMARISER          qwen (paper setting, needs a GPU) | api | fake        [qwen if a GPU is found, else api]
  SUMMARY_API_BASE    OpenAI-compatible endpoint for SUMMARISER=api         [https://api.groq.com/openai/v1]
  SUMMARY_API_MODEL   model name at that endpoint                           [openai/gpt-oss-20b]
  SUMMARY_API_KEY     its key (or GROQ_API_KEY)                             []
  APP_FAKE=1          no models at all: fake transcripts/summaries to try the interface
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _env(name, default):
    return os.environ.get(name, default)


JOBS_DIR = Path(_env("JOBS_DIR", ROOT / "jobs"))
MODELS_DIR = Path(_env("MODELS_DIR", ROOT / "models"))
OURS_MODEL_DIR = _env("OURS_MODEL_DIR", str(MODELS_DIR / "whisper-small-hinglish-ct2"))
TRELIS_MODEL_DIR = _env("TRELIS_MODEL_DIR", str(MODELS_DIR / "trelis-ct2"))
TRELIS_HF = "Trelis/whisper-hinglish-preview"
FAKE = _env("APP_FAKE", "0") == "1"


def _has_cuda():
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


DEVICE = _env("DEVICE", "auto")
if DEVICE == "auto":
    DEVICE = "cuda" if (not FAKE and _has_cuda()) else "cpu"
COMPUTE_TYPE = _env("COMPUTE_TYPE", "float16" if DEVICE == "cuda" else "int8")

# ---- Recognisers: the paper's four, decoded as in the paper ----
MODELS = {
    "whisper-small": {"label": "whisper-small (base)", "short": "small", "path": "small", "without_timestamps": False,
                      "params": "244M", "colour": "#DD8452"},
    "ours":          {"label": "whisper-small (ours)", "short": "small FT (ours)", "path": OURS_MODEL_DIR, "without_timestamps": True,
                      "params": "244M", "colour": "#55A868"},
    "large-v3":      {"label": "whisper-large-v3", "short": "large-v3", "path": "large-v3", "without_timestamps": False,
                      "params": "1.55B", "colour": "#8172B3"},
    "trelis":        {"label": "Trelis (large-v3 Hinglish)", "short": "Trelis", "path": TRELIS_MODEL_DIR, "without_timestamps": False,
                      "params": "1.55B", "colour": "#4C72B0"},
}
VAD_MAX_CLIP_SEC = 15.0
BEAM_SIZE = 5
# Whisper's own fallback thresholds, used for the confidence flags and the screen-text gate
GATE_LOGPROB = -1.0
GATE_COMPRESSION = 2.4

# ---- Summariser ----
QWEN_MODEL = "Qwen/Qwen2.5-7B-Instruct"
QWEN_REVISION = "a09a35458c702b33eeacc393d103063234e8bc28"
QWEN_MAX_NEW_TOKENS = 320
SUMMARISER = _env("SUMMARISER", "fake" if FAKE else ("qwen" if DEVICE == "cuda" else "api"))
SUMMARY_API_BASE = _env("SUMMARY_API_BASE", "https://api.groq.com/openai/v1")
SUMMARY_API_MODEL = _env("SUMMARY_API_MODEL", "openai/gpt-oss-20b")
SUMMARY_API_KEY = _env("SUMMARY_API_KEY", _env("GROQ_API_KEY", ""))

# ---- Screen text (OCR) ----
OCR_FPS = 0.5             # one frame every 2 s, as in the paper
OCR_HASH_BITS = 6         # keep a frame only if its perceptual hash changed by more than this
OCR_MIN_CONF = 60
NOVELTY_COVERED_SHARE = 0.5

API_URL = _env("API_URL", "http://localhost:8000")
JOBS_DIR.mkdir(parents=True, exist_ok=True)
