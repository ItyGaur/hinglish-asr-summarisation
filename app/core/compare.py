"""Comparisons shown in the interface. No model is needed here: everything is computed from the saved text."""
import re
from collections import Counter

from core.metrics import DEVA, LATN, norm_for_match, sn_metrics, skeleton, wer_cer

STOP = set("""about above after again also another because been before being below between both could does doing down
during each from further have having here into itself just more most only other over same should some such than that
their them then there these they this those through under until very were what when where which while will with would
your yours tutorial summary speaker explains shows covers using used user users also how the and for can its it's
learn learned demonstrates describes discusses process steps step video first next finally including include includes
various different well like make makes made need needs""".split())


def script_mix(text):
    words = norm_for_match(text).split()
    if not words:
        return {"words": 0, "devanagari": 0.0, "latin": 0.0}
    d = sum(bool(DEVA.search(w)) for w in words)
    l = sum(bool(LATN.search(w)) for w in words)
    return {"words": len(words), "devanagari": d / len(words), "latin": l / len(words)}


def _keys(word):
    k = {word}
    s = skeleton(word)
    if len(s) >= 2:
        k.add("sk:" + s)
    return k


def mark_unique_words(texts):
    """texts: {model: clip text}. For each model, the words that NO other model produced in the same clip
    (cross-script spellings count as the same word). Many unique words = this model disagrees with the rest."""
    toks = {m: norm_for_match(t).split() for m, t in texts.items()}
    keys = {m: set().union(*[_keys(w) for w in ws]) if ws else set() for m, ws in toks.items()}
    out = {}
    for m, ws in toks.items():
        others = set().union(*[keys[o] for o in toks if o != m]) if len(toks) > 1 else set()
        out[m] = [(w, len(toks) > 1 and not (_keys(w) & others)) for w in ws]
    return out


def pairwise_disagreement(full_texts):
    """snWER of model B against model A as a stand-in reference (rows = reference). Without a human transcript this
    shows which recognisers agree with each other, not which one is right."""
    ms = list(full_texts)
    return {a: {b: (0.0 if a == b else sn_metrics([full_texts[a]], [full_texts[b]], {})[0]) for b in ms} for a in ms}


def reference_metrics(reference, full_texts):
    out = {}
    for m, t in full_texts.items():
        w, c = wer_cer([reference], [t])
        sn, pairs, _ = sn_metrics([reference], [t], {})
        out[m] = {"WER": w, "CER": c, "snWER": sn, "script-only errors forgiven": len(pairs)}
    return out


TERM = re.compile(r"\"[^\"]{2,40}\"|'[^']{2,40}'|[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]")


def key_terms(summary):
    terms = set()
    for t in TERM.findall(summary):
        if t[0] in "\"'":
            terms.add(t.strip("\"'").lower())
            continue
        low = t.lower().rstrip(".")
        if len(low) >= 4 and low not in STOP:
            terms.add(low)
    return terms


def term_coverage(summaries, max_terms=40):
    """Which content terms appear in which summary. Terms in all summaries are listed last."""
    sets = {k: key_terms(v) for k, v in summaries.items() if v}
    df = Counter(t for s in sets.values() for t in s)
    n = len(sets)
    terms = sorted(df, key=lambda t: (df[t] == n, -df[t], t))
    terms = [t for t in terms if df[t] < n][:max_terms] + [t for t in terms if df[t] == n][:10]
    return {"terms": terms, "present": {k: [t in s for t in terms] for k, s in sets.items()},
            "unique": {k: sorted(t for t in s if df[t] == 1) for k, s in sets.items()},
            "shared_by_all": sorted(t for t in df if df[t] == n)}


def _lcs(a, b):
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return prev[-1]


def rouge_l(a, b):
    x, y = norm_for_match(a).split(), norm_for_match(b).split()
    if not x or not y:
        return 0.0
    l = _lcs(x, y)
    p, r = l / len(y), l / len(x)
    return 0.0 if l == 0 else 2 * p * r / (p + r)


def summary_similarity(summaries):
    ks = [k for k, v in summaries.items() if v]
    return {a: {b: (1.0 if a == b else rouge_l(summaries[a], summaries[b])) for b in ks} for a in ks}
