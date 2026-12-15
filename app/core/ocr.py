"""Screen text from tutorial videos, exactly as in the paper.

1. sample one frame every 2 s; keep a frame only when its perceptual hash changed by more than 6 bits
2. Tesseract (English, sparse-text mode --psm 11, frame upscaled 2x, words with confidence > 60)
3. the paper's frozen cleaning rules (copied verbatim from scripts/clean_screen.py)
4. the Phase 3 novelty filter: drop lines that the transcript already says
"""
import glob
import os
import re
import subprocess
import tempfile

import pandas as pd

import config
from core.metrics import DEVA, skeleton

try:
    from wordfreq import zipf_frequency
except ImportError:                       # wordfreq missing: treat every alphabetic word as English
    def zipf_frequency(w, lang):
        return 3.0 if w.isalpha() else 0.0


def ocr_video(path, progress=None):
    """Returns a DataFrame of OCR lines: t (seconds), text, conf."""
    if config.FAKE:
        from core import fake
        return fake.ocr_lines()
    import pytesseract, imagehash
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={config.OCR_FPS}", f"{tmp}/f_%05d.png"],
                       check=True)
        frames = sorted(glob.glob(f"{tmp}/f_*.png"))
        kept, prev = [], None
        for i, fp in enumerate(frames):
            h = imagehash.phash(Image.open(fp))
            if prev is None or h - prev > config.OCR_HASH_BITS:
                kept.append((i / config.OCR_FPS, fp))
                prev = h
        seen, lines = set(), []
        for k, (t, fp) in enumerate(kept):
            img = Image.open(fp).convert("L")
            img = img.resize((img.width * 2, img.height * 2))
            d = pytesseract.image_to_data(img, lang="eng", config="--psm 11", output_type=pytesseract.Output.DATAFRAME)
            d = d[(d.conf > config.OCR_MIN_CONF) & d.text.notna()]
            d["text"] = d.text.astype(str).str.strip()
            d = d[d.text.str.len() > 0]
            for _, g in d.groupby(["block_num", "par_num", "line_num"]):
                txt = " ".join(g.text)
                norm = re.sub(r"[^a-z0-9+.>/_\- ]", "", txt.lower()).strip()
                if sum(ch.isalpha() for ch in norm) < 3 or norm in seen:
                    continue
                seen.add(norm)
                lines.append({"t": round(t, 1), "text": txt, "conf": round(float(g.conf.mean()), 1)})
            if progress:
                progress((k + 1) / len(kept))
    return pd.DataFrame(lines, columns=["t", "text", "conf"])


# ---------------- the paper's cleaning rules (verbatim from scripts/clean_screen.py) ----------------
CAP = 2000
BULLET = re.compile(r"^[\s»>«@®©•*=+\-–—~|e]{1,4}\s+(?=\S)|^[»>«@®©•]+")
CREDITS = re.compile(r"national mission|\bict\b|sakshat|talk to a teacher|desicrew|spoken[ -]?tutorial|script and "
                     r"narration|contributed by|it for change|https?:|www\.|\.org\b|\.ac\.in|mhrd|workshop|certificate|"
                     r"acknowledg|government of india|iit bombay|nmeict|what_is_a|bandwidth|online test|"
                     r"write to contact|pvt\.? ?ltd", re.I)
STATUS = re.compile(r"\||\bln\s*\d|\bcol\s*\d|page\s*\d+\s*/\s*\d+|slide\s*\d+\s*/\s*\d+|\d{1,2}:\d{2}\s*[ap]m|"
                    r"\binsrt\b|\bstd\b|tab width|\bins\b$|ttt@ttt|recordmydesktop|applications places", re.I)
MENU = set("file edit view insert format tools table window help slide show search documents go message "
           "applications places system bookmarks history project run terminal".split())
CODE = re.compile(r"[;{}#$]|\(\s*\)|\w\(|\./\w|%[ds]|==|\bgcc\b|\bprintf\b|\bscanf\b|\bint\b|\bchar\b|"
                  r"\bvoid\b|\breturn\b|\.c\b|\.h\b|->|\bargc\b|\bargv\b")
WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def is_word(w):
    return zipf_frequency(w.lower().strip("'-"), "en") >= 2.0


def classify(text):
    t = BULLET.sub("", text).strip()
    words = WORD.findall(t)
    if not t:
        return t, "drop:empty"
    if CREDITS.search(t):
        return t, "drop:credits"
    if STATUS.search(t):
        return t, "drop:status_bar"
    if words and sum(w.lower() in MENU for w in words) / len(words) >= 0.6:
        return t, "drop:menu_bar"
    if CODE.search(t) and len(t) >= 6:
        return t, "keep:code"
    if len(words) >= 4 and sum(is_word(w) for w in words) / len(words) >= 0.75:
        return t, "keep:sentence"
    return t, "drop:fragment"


def clean_window(g):
    """g: DataFrame of one window's raw lines with columns t, text (any order). Returns (text, log rows)."""
    log, kept = [], []
    for t, raw in zip(g.t, g.text):
        txt, why = classify(str(raw))
        log.append(dict(t=t, raw=raw, cleaned=txt, decision=why))
        if why.startswith("keep"):
            kept.append([t, txt])
    merged = []                                                     # rule 7
    for t, txt in kept:
        if merged and merged[-1][0] == t and not re.search(r"[.!?:;]$", merged[-1][1]) and txt[:1].islower():
            merged[-1][1] += " " + txt
        else:
            merged.append([t, txt])
    final, seen = [], []                                            # rule 8
    for t, txt in merged:
        ws = {w.lower() for w in WORD.findall(txt)}
        if ws and any(len(ws & s) / len(ws) >= 0.8 for s in seen):
            continue
        seen.append(ws)
        final.append(f"[{int(t // 60):02d}:{int(t % 60):02d}] {txt}")
    out = "\n".join(final)
    if len(out) > CAP:                                              # rule 9
        out = out[:CAP].rsplit("\n", 1)[0]
    return out, len(final), log


def raw_text(lines, cap=6000):
    out = "\n".join(f"[{int(t // 60):02d}:{int(t % 60):02d}] {x}" for t, x in zip(lines.t, lines.text))
    return out[:cap].rsplit("\n", 1)[0] if len(out) > cap else out


def clean_text_lines(lines):
    """Cleaned screen text (paper rules) + a log of every line's keep/drop decision."""
    if lines.empty:
        return "", 0, []
    return clean_window(lines.sort_values("t", kind="stable"))


# ---------------- Phase 3 novelty filter ----------------
STOP = set('''about above after again against also because been before being below between both cannot could does doing
down during each from further have having here into itself just more most once only other over same should some such than
that their theirs them then there these they this those through under until very were what when where which while will
with would your yours open click select press type window menu file name using used next shown'''.split())
_TS = re.compile(r"^\[\d\d:\d\d\]\s*")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*|[\u0900-\u097F]+")

def content_words(line):
    ws = [w.lower() for w in _WORD.findall(_TS.sub("", line))]
    return [w for w in ws if len(w) >= 4 and w not in STOP and not w.isdigit()]

def transcript_index(text):
    words = [w.lower() for w in _WORD.findall(str(text))]
    sk = {skeleton(w) for w in words if DEVA.search(w)}
    return set(words), {k for k in sk if len(k) >= 3}

def word_covered(w, idx):
    latin, deva_sk = idx
    if w in latin:
        return True
    k = skeleton(w)
    return len(k) >= 3 and k in deva_sk

def novelty_filter(screen_text, transcript):
    idx = transcript_index(transcript)
    kept, dropped = [], []
    for line in str(screen_text).splitlines():
        if not line.strip():
            continue
        cw = content_words(line)
        share = (sum(word_covered(w, idx) for w in cw) / len(cw)) if cw else 0.0
        (dropped if cw and share >= config.NOVELTY_COVERED_SHARE else kept).append(line)
    return "\n".join(kept), kept, dropped
