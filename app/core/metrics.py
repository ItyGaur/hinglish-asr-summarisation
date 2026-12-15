"""Text normalisation, WER/CER and script-normalised WER (snWER).
Copied verbatim from the Phase 1 notebook so the app scores transcripts exactly like the paper."""
import os, re, json, time, shutil, subprocess, unicodedata, random, zlib, html, glob, io, base64, sys, functools
from pathlib import Path
import numpy as np
import pandas as pd
import jiwer

def clean_text(s):
    return " ".join(unicodedata.normalize("NFC", s).split())

def norm_for_match(s):
    # NFC, lower-case, punctuation/symbols (incl. danda) removed; Devanagari matras KEPT.
    s = unicodedata.normalize("NFC", str(s)).lower()
    s = "".join(" " if unicodedata.category(ch)[0] in "PS" else ch for ch in s)
    return " ".join(s.split())

def wer_cer(refs, hyps):
    pairs = [(norm_for_match(r), norm_for_match(h)) for r, h in zip(refs, hyps)]
    pairs = [(r, h) for r, h in pairs if r]
    if not pairs:
        return float("nan"), float("nan")
    R, H = map(list, zip(*pairs))
    return jiwer.wer(R, H), jiwer.cer(R, H)

DEVA = re.compile(r"[ऀ-ॿ]")

LATN = re.compile(r"[a-z]")

_DEVA_CONS = {
    "क": "k", "ख": "k", "ग": "g", "घ": "g", "ङ": "n", "च": "c", "छ": "c", "ज": "s", "झ": "s", "ञ": "n",
    "ट": "t", "ठ": "t", "ड": "d", "ढ": "d", "ण": "n", "त": "t", "थ": "t", "द": "d", "ध": "d", "न": "n",
    "प": "p", "फ": "f", "ब": "b", "भ": "b", "म": "m", "य": "", "र": "r", "ल": "l", "व": "v",
    "श": "s", "ष": "s", "स": "s", "ह": "h", "ळ": "l", "ं": "n",
}

_NUKTA = "़"

def _collapse(x):
    return re.sub(r"(.)\1+", r"\1", x)

@functools.lru_cache(maxsize=None)
def skeleton(word):
    # Consonant skeleton used only to compare an English word with its Devanagari spelling.
    w = unicodedata.normalize("NFD", str(word).lower())
    if DEVA.search(w):
        w = w.replace("ड" + _NUKTA, "र").replace("ढ" + _NUKTA, "र").replace(_NUKTA, "")
        w = re.sub("ं(?=[पफबभम])", "म", w)        # anusvara before p/b/m sounds like "m" (कंप्यूटर = computer)
        return _collapse("".join(_DEVA_CONS.get(ch, ch if ch.isdigit() else "") for ch in w))
    w = re.sub(r"[^a-z0-9]", "", w)
    for a, b in (("tion", "sn"), ("sion", "sn"), ("ture", "Cr"), ("ph", "f"), ("ck", "k"), ("ch", "C"),
                 ("sh", "s"), ("th", "t"), ("x", "ks"), ("q", "k"), ("z", "s"), ("j", "s")):
        w = w.replace(a, b)
    w = re.sub(r"c(?=[eiy])", "s", w).replace("c", "k").replace("C", "c")
    w = re.sub(r"w$", "", w).replace("w", "v")
    w = re.sub(r"(?<=[bcdfgklmnprstv])h", "", w)
    w = re.sub(r"[aeiouy]", "", w)
    return _collapse(w)

@functools.lru_cache(maxsize=None)
def _script(w):
    return "deva" if DEVA.search(w) else ("latn" if LATN.search(w) else "other")

def script_equivalent(r, h, lexicon, min_len=2):
    if r == h:
        return True
    sr, sh = _script(r), _script(h)
    if {sr, sh} != {"deva", "latn"}:
        return False                             # same-script substitutions are never forgiven
    d, l = (r, h) if sr == "deva" else (h, r)
    if lexicon.get(d) == l:
        return True
    k = skeleton(d)
    return len(k) >= min_len and k == skeleton(l)

def sn_align(ref_words, hyp_words, lexicon):
    # Levenshtein alignment where cross-script transliteration pairs cost 0. Returns (errors, forgiven pairs).
    n, m = len(ref_words), len(hyp_words)
    D = np.zeros((n + 1, m + 1), dtype=np.int32)
    D[:, 0] = np.arange(n + 1)
    D[0, :] = np.arange(m + 1)
    eq = [[script_equivalent(r, h, lexicon) for h in hyp_words] for r in ref_words]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i, j] = min(D[i - 1, j] + 1, D[i, j - 1] + 1, D[i - 1, j - 1] + (0 if eq[i - 1][j - 1] else 1))
    pairs, i, j = [], n, m
    while i > 0 and j > 0:
        if D[i, j] == D[i - 1, j - 1] + (0 if eq[i - 1][j - 1] else 1):
            if eq[i - 1][j - 1] and ref_words[i - 1] != hyp_words[j - 1]:
                pairs.append((ref_words[i - 1], hyp_words[j - 1]))
            i, j = i - 1, j - 1
        elif D[i, j] == D[i - 1, j] + 1:
            i -= 1
        else:
            j -= 1
    return int(D[n, m]), pairs

def sn_metrics(refs, hyps, lexicon):
    errs = words = 0
    pairs = []
    for r, h in zip(refs, hyps):
        R, H = norm_for_match(r).split(), norm_for_match(h).split()
        if not R:
            continue
        e, p = sn_align(R, H, lexicon)
        errs += e
        words += len(R)
        pairs += p
    return errs / max(words, 1), pairs, words