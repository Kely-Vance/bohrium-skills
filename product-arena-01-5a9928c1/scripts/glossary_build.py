#!/usr/bin/env python3
"""glossary_build.py — deterministic candidate-term extraction for building a
translation glossary (red-candidate).

Input: a normalized source.json of the form
  {"file": "...", "pages": N, "language": "en",
   "paragraphs": [{"id": "p-1", "text": "...", "kind": "body",
                   "page": 1, "region": [x0,y0,x1,y1]}, ...]}

Output: glossary_candidates.json with candidate terms, frequencies, patterns and
short context snippets. This is a *proposal generator*, not the final glossary:
the Agent must review, translate and lock each entry before translation.

Patterns (all stdlib):
  * acronym     — all-caps tokens, e.g. DNA, LSTM
  * abbr_pair   — "Full Term (ABBR)" parenthetical definitions
  * caps_phrase — runs of title-cased words, e.g. Monte Carlo method
  * compound    — recurring lowercase 2/3-grams, e.g. diffusion coefficient

Exit code: 0 = success, 2 = input error. Use --self-test.
"""
import argparse
import json
import re
import sys
from collections import Counter

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "of", "in", "on", "at", "to", "for",
    "with", "by", "as", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "can", "could",
    "may", "might", "shall", "should", "must", "not", "no", "this", "that",
    "these", "those", "it", "its", "they", "them", "their", "we", "our", "you",
    "your", "he", "she", "his", "her", "i", "from", "into", "onto", "over",
    "under", "between", "among", "through", "during", "before", "after",
    "above", "below", "up", "down", "out", "off", "about", "against", "than",
    "too", "very", "just", "also", "thus", "hence", "therefore", "however",
    "moreover", "furthermore", "then", "now", "here", "there", "where",
    "which", "who", "whom", "whose", "what", "when", "why", "how", "all",
    "any", "both", "each", "few", "more", "most", "other", "some", "such",
    "only", "own", "same", "so", "if", "because", "while", "although",
    "though", "since", "until", "unless", "whereas", "via", "per", "vs",
    "e.g", "eg", "i.e", "ie", "et", "al", "show", "shown", "shows", "show",
    "use", "used", "using", "based", "result", "results", "study", "studies",
    "paper", "model", "models", "method", "methods", "data", "value", "values",
    "figure", "fig", "table", "section", "equation", "equations", "term",
    "terms", "case", "cases", "number", "numbers", "new", "one", "two",
    "three", "first", "second", "third", "example", "examples", "respectively",
    "obtained", "observed", "reported", "proposed", "found", "find", "using",
    "can", "may", "between", "respect", "note", "notes", "part", "parts",
    "form", "forms", "total", "order", "system", "systems",
}

WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]*")
ACRONYM_RE = re.compile(r"\b[A-Z]{2,8}\b")
ABBR_PAIR_RE = re.compile(
    r"([A-Z][A-Za-z0-9\-]*(?:\s+[A-Z][A-Za-z0-9\-]*){0,4})\s*\(([A-Z]{2,8})\)")
CAP_PHRASE_RE = re.compile(
    r"\b[A-Z][a-z]+(?:-[A-Z][a-z]+)*(?:\s+[A-Z][a-z]+(?:-[A-Z][a-z]+)*){0,3}\b")


def _snippets(text, term):
    out = []
    low = text.lower()
    pos = low.find(term.lower())
    while pos != -1 and len(out) < 3:
        s = max(0, pos - 40)
        e = min(len(text), pos + len(term) + 40)
        snip = text[s:e].replace("\n", " ")
        out.append(snip)
        pos = low.find(term.lower(), pos + 1)
    return out


def _is_clean_caps(phrase):
    words = re.findall(r"[A-Za-z0-9\-]+", phrase)
    if not words:
        return False
    if words[0].lower() in STOPWORDS:
        return False
    return True


def build(source, min_len=2, min_freq=2):
    paras = source.get("paragraphs") or []
    freq = Counter()
    contexts = {}
    patterns = {}

    for p in paras:
        if not isinstance(p, dict):
            continue
        text = p.get("text") or ""
        pid = p.get("id")
        if not text:
            continue

        # acronyms
        for m in ACRONYM_RE.finditer(text):
            term = m.group(0)
            if term.lower() in STOPWORDS:
                continue
            freq[term] += 1
            patterns.setdefault(term, "acronym")
            contexts.setdefault(term, []).append((pid, text))

        # abbr pairs
        for m in ABBR_PAIR_RE.finditer(text):
            full, abbr = m.group(1).strip(), m.group(2)
            if abbr.lower() in STOPWORDS:
                continue
            freq[full] += 1
            patterns.setdefault(full, "abbr_pair")
            contexts.setdefault(full, []).append((pid, text))
            freq[abbr] += 1
            patterns.setdefault(abbr, "abbr_pair")
            contexts.setdefault(abbr, []).append((pid, text))

        # title-cased phrases (skip the sentence-initial token)
        sentences = re.split(r"(?<=[.!?])\s+", text)
        for sent in sentences:
            if not sent.strip():
                continue
            first_token = WORD_RE.match(sent.strip())
            for m in CAP_PHRASE_RE.finditer(sent):
                phrase = m.group(0)
                if first_token and m.start() == first_token.start():
                    continue
                if not _is_clean_caps(phrase):
                    continue
                if len(phrase) < min_len:
                    continue
                freq[phrase] += 1
                patterns.setdefault(phrase, "caps_phrase")
                contexts.setdefault(phrase, []).append((pid, text))

        # recurring lowercase compounds (2/3-grams)
        words = [w for w in WORD_RE.findall(text)
                 if w.lower() not in STOPWORDS and len(w) >= 2]
        for n in (2, 3):
            for i in range(len(words) - n + 1):
                gram = " ".join(words[i:i + n])
                if gram.lower() in STOPWORDS:
                    continue
                # require at least one non-common content word
                freq[gram] += 1
                patterns.setdefault(gram, "compound")
                contexts.setdefault(gram, []).append((pid, text))

    candidates = []
    for term, n in freq.items():
        if n < min_freq or len(term) < min_len:
            continue
        if term.lower() in STOPWORDS:
            continue
        cs = []
        for pid, text in contexts.get(term, [])[:3]:
            cs.append({"paragraph": pid,
                       "snippet": _snippets(text, term)[:1] or [""]})
        candidates.append({
            "source": term,
            "pattern": patterns.get(term, "unknown"),
            "frequency": n,
            "contexts": [{"paragraph": c[0], "snippet": c[1][0] if c[1] else ""}
                         for c in contexts.get(term, [])[:3]],
        })

    candidates.sort(key=lambda c: (-c["frequency"], -len(c["source"]),
                                   c["source"].lower()))
    return candidates


def main(argv):
    ap = argparse.ArgumentParser(
        description="Deterministic candidate-term extraction from source.json.")
    ap.add_argument("source_json", nargs="?", default="-",
                    help="path to source.json, or '-' for stdin (default: -)")
    ap.add_argument("out_json", nargs="?", default="-",
                    help="path to write candidates JSON, or '-' for stdout")
    ap.add_argument("--min-len", type=int, default=2,
                    help="minimum term length in chars (default 2)")
    ap.add_argument("--min-freq", type=int, default=2,
                    help="minimum occurrence frequency (default 2)")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        if args.source_json == "-":
            raw = sys.stdin.read()
        else:
            with open(args.source_json, "r", encoding="utf-8") as fh:
                raw = fh.read()
        source = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    if not isinstance(source, dict):
        print("INPUT ERROR: source.json root must be an object", file=sys.stderr)
        return 2

    candidates = build(source, min_len=args.min_len, min_freq=args.min_freq)
    out = json.dumps({
        "file": source.get("file"),
        "language": source.get("language", "en"),
        "candidates": candidates,
        "note": "proposals only; review, translate and lock each term before use",
    }, ensure_ascii=False, indent=2)

    if args.out_json == "-":
        print(out)
    else:
        with open(args.out_json, "w", encoding="utf-8") as fh:
            fh.write(out + "\n")
    return 0


def _self_test():
    source = {
        "file": "demo.pdf", "pages": 1, "language": "en",
        "paragraphs": [
            {"id": "p-1", "text": "The diffusion coefficient is large. "
             "We used Molecular Dynamics (MD) and a Monte Carlo method."},
            {"id": "p-2", "text": "The diffusion coefficient was measured. "
             "MD simulations and the Monte Carlo method agree."},
        ],
    }
    cands = {c["source"]: c for c in build(source, min_freq=2, min_len=2)}
    assert "MD" in cands and cands["MD"]["pattern"] == "acronym", cands.keys()
    assert "diffusion coefficient" in cands, cands.keys()
    assert cands["diffusion coefficient"]["pattern"] == "compound"
    assert "Monte Carlo" in cands, cands.keys()
    assert cands["Monte Carlo"]["pattern"] == "caps_phrase"
    assert "Molecular Dynamics" in cands, cands.keys()
    # frequency sanity
    assert cands["diffusion coefficient"]["frequency"] >= 2
    print("self-test PASS: glossary_build.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
