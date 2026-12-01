#!/usr/bin/env python3
"""evidence_align.py — assertion<->evidence alignment gate (red candidate).

Superset of the blue alignment gate: same quote-substring / offsets / paragraph
/ granularity checks, plus a measured evidence-minimality ratio and a
consistency check between the declared `minimality` field and the actual quote
length (a "minimal_contiguous" quote that is in fact the whole paragraph is a
contradiction).

Reads a result.json and a source-text index (paragraphs.json) and verifies the
two things that make a Nanopublication "traceable back to the original paper":

  1. evidence.quote is a real fragment of the referenced paragraph (after
     whitespace normalization) and evidence.offsets, when present, actually
     point at that fragment in the raw paragraph text;
  2. decomposition granularity: a single assertion must NOT be a near-copy of
     the whole source paragraph (over-broad) — the "拆得细" gate.

paragraphs.json shape (produced by the Agent during step 2 of the workflow):

  {
    "source_id": "src-1",
    "title": "...", "authors": ["..."], "year": 2020, "version": "v1",
    "identifiers": {"doi": "..."},
    "paragraphs": [
      {"paragraph_id": "p-1", "section": "Results", "page": 3,
       "text": "full paragraph text ..."}
    ]
  }

Exit code: 0 = all aligned, 1 = alignment/granularity violations, 2 = input
error. Warnings (e.g. possibly compound statement) are printed but do not fail.

This is intentionally a *fragment-level* check, not a truth check: "the quote
exists and is minimal-ish" is mechanical; "the quote actually supports the
claim" remains the Agent's semantic duty, enforced by the step-5 re-read loop.
"""
import argparse
import json
import re
import sys
from difflib import SequenceMatcher

GRANULARITY_RATIO = 0.9
MAX_STATEMENT_CHARS = 600


def _norm(s):
    if not isinstance(s, str):
        return ""
    return re.sub(r"\s+", " ", s).strip()


def _sentence_count(s):
    # ". " / "! " / "? " followed by a capital/Chinese char => sentence boundary.
    return len(re.findall(r"[.!?\u3002\uff01\uff1f]\s+[A-Z\u4e00-\u9fff]", s))


def load_paragraphs(path):
    with open(path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    if not isinstance(doc, dict):
        raise ValueError("paragraphs.json root must be an object")
    paragraphs = doc.get("paragraphs")
    if not isinstance(paragraphs, list):
        raise ValueError("paragraphs.json must contain a paragraphs list")
    index = {}
    for p in paragraphs:
        if not isinstance(p, dict) or not _norm(p.get("paragraph_id")):
            raise ValueError("each paragraph needs a non-empty paragraph_id")
        pid = p["paragraph_id"]
        if pid in index:
            raise ValueError("duplicate paragraph_id %r" % pid)
        index[pid] = {
            "text": p.get("text") if isinstance(p.get("text"), str) else "",
            "page": p.get("page"),
            "section": p.get("section"),
        }
    return doc, index


def check(result, paragraph_index, granularity_ratio=GRANULARITY_RATIO,
          max_statement_chars=MAX_STATEMENT_CHARS):
    """Return (errors, warnings) given a parsed result dict and a
    {paragraph_id: {text, page, section}} index. Granularity thresholds are
    injectable for CLI overrides and self-testing."""
    errors, warnings = [], []

    if not isinstance(result, dict):
        return ["result root must be a JSON object"], []

    nps = result.get("nanopublications")
    if not isinstance(nps, list) or not nps:
        return ["nanopublications must be a non-empty list"], []

    for i, np in enumerate(nps):
        where = "nanopublications[%d]" % i
        if not isinstance(np, dict):
            errors.append("%s: must be an object" % where)
            continue
        ev = np.get("evidence")
        if not isinstance(ev, dict):
            errors.append("%s: evidence must be an object" % where)
            continue
        loc = ev.get("location") or {}
        pid = loc.get("paragraph_id")
        para = paragraph_index.get(pid) if isinstance(pid, str) else None
        if para is None:
            errors.append("%s: evidence.location.paragraph_id %r not found in "
                          "paragraphs.json" % (where, pid))
            continue

        text = para["text"]
        quote = ev.get("quote")
        nq = _norm(quote)
        nt = _norm(text)
        if not nq:
            errors.append("%s: evidence.quote is empty" % where)
            continue
        if nt and nq not in nt:
            # substring fails: show the divergence, do not guess
            errors.append("%s: evidence.quote is not a fragment of paragraph "
                          "%r (whitespace-normalized substring failed)"
                          % (where, pid))
            warnings.append("%s: quote not found — no evidence alignment; do "
                            "not ship as 'direct'" % where)
        else:
            # offsets (when given) must point at the quote in the raw text
            offs = ev.get("offsets")
            if isinstance(offs, (list, tuple)) and len(offs) == 2 and \
                    all(isinstance(x, int) for x in offs):
                s, e = offs
                if s < 0 or e < s or e > len(text):
                    errors.append("%s: evidence.offsets %r out of range for "
                                  "paragraph length %d" % (where, offs, len(text)))
                else:
                    seg = _norm(text[s:e])
                    if seg != nq:
                        seg_ratio = SequenceMatcher(None, seg, nq).ratio()
                        if seg_ratio >= 0.85:
                            warnings.append("%s: offsets approximate (segment "
                                            "similarity %.0f%%) — prefer exact "
                                            "character range" % (where,
                                                                 seg_ratio * 100))
                        else:
                            errors.append("%s: evidence.offsets point at text "
                                          "that does not match the quote "
                                          "(similarity %.0f%%)"
                                          % (where, seg_ratio * 100))
            elif offs is not None:
                errors.append("%s: evidence.offsets must be [start, end] ints "
                              "or null" % where)

        # page consistency (when both are given)
        if isinstance(para.get("page"), int) and isinstance(loc.get("page"), int):
            if para["page"] != loc["page"]:
                warnings.append("%s: location.page=%s but paragraph page=%s"
                                % (where, loc.get("page"), para["page"]))

        # ---- granularity gate (拆得细) ----
        stmt = _norm(np.get("assertion", {}).get("statement")) \
            if isinstance(np.get("assertion"), dict) else ""
        if nt and stmt:
            ratio = SequenceMatcher(None, stmt, nt).ratio()
            if ratio >= granularity_ratio:
                errors.append("%s: over-broad — statement is ~%.0f%% of the "
                              "whole paragraph; split it into single claims"
                              % (where, ratio * 100))
            if len(stmt) > max_statement_chars:
                warnings.append("%s: statement length %d > %d — likely not a "
                                "single claim" % (where, len(stmt),
                                                  max_statement_chars))
            if _sentence_count(stmt) >= 1:
                warnings.append("%s: statement appears to contain multiple "
                                "sentences — verify single-claim granularity"
                                % where)
        # evidence minimality hint (red: also measure quote/paragraph ratio)
        if nt and nq:
            if _norm(quote) == nt:
                # quoting the whole paragraph is only a *contradiction* with
                # minimal_contiguous when the paragraph has >1 sentence (a
                # single-sentence paragraph quoted whole can legitimately be
                # "exact").
                if isinstance(ev, dict) and \
                        ev.get("minimality") == "minimal_contiguous" and \
                        _sentence_count(nt) >= 1:
                    errors.append("%s: evidence.minimality=minimal_contiguous "
                                  "but quote is a whole multi-sentence "
                                  "paragraph (contradiction)" % where)
                else:
                    warnings.append("%s: evidence.quote is the whole paragraph; "
                                    "confirm it is the minimal supporting unit"
                                    % where)
            elif len(nq) / max(1, len(nt)) >= 0.8:
                warnings.append("%s: evidence.quote covers %.0f%% of the "
                                "paragraph — likely not minimal"
                                % (where, 100 * len(nq) / max(1, len(nt))))

    # coverage quality (warning only)
    direct = inferred = 0
    for np in nps:
        if isinstance(np, dict) and isinstance(np.get("provenance"), dict):
            if np["provenance"].get("evidence_type") == "inferred":
                inferred += 1
            elif np["provenance"].get("evidence_type") == "direct":
                direct += 1
    if inferred and not direct:
        warnings.append("all assertions are 'inferred' with no direct quote — "
                        "traceability is weak; prefer direct evidence or say so "
                        "in uncertainty")
    return errors, warnings


def main(argv):
    ap = argparse.ArgumentParser(
        description="Assertion<->evidence alignment gate for nanopublication "
                    "result.json (red candidate).")
    ap.add_argument("result_json", nargs="?", default="-",
                    help="path to result.json, or '-' for stdin (default: -)")
    ap.add_argument("--paragraphs", required=False, default=None,
                    help="path to paragraphs.json source-text index (required "
                         "when result_json is a file)")
    ap.add_argument("--granularity-ratio", type=float, default=GRANULARITY_RATIO,
                    help="statement/paragraph similarity above which an "
                         "assertion is over-broad (default: %.2f)"
                         % GRANULARITY_RATIO)
    ap.add_argument("--max-statement-chars", type=int,
                    default=MAX_STATEMENT_CHARS,
                    help="statement length warning threshold (default: %d)"
                         % MAX_STATEMENT_CHARS)
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    if args.paragraphs is None:
        print("INPUT ERROR: --paragraphs is required (path to paragraphs.json)",
              file=sys.stderr)
        return 2

    try:
        if args.result_json == "-":
            raw = sys.stdin.read()
        else:
            with open(args.result_json, "r", encoding="utf-8") as fh:
                raw = fh.read()
        result = json.loads(raw)
        _doc, index = load_paragraphs(args.paragraphs)
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    errors, warnings = check(result, index,
                             granularity_ratio=args.granularity_ratio,
                             max_statement_chars=args.max_statement_chars)
    for w in warnings:
        print("WARN: %s" % w)
    if errors:
        print("FAIL: %d alignment/granularity violation(s)" % len(errors))
        for e in errors:
            print("  - %s" % e)
        return 1
    print("PASS: every assertion's evidence quote aligns with a source "
          "paragraph and no assertion is an over-broad copy")
    return 0


def _self_test():
    para = {
        "source_id": "src-1", "title": "Test", "authors": ["A"], "year": 2020,
        "version": "v1", "identifiers": {"doi": "10.0/x"},
        "paragraphs": [{
            "paragraph_id": "p-1", "section": "Results", "page": 3,
            "text": "Drug X significantly reduced biomarker Y in patients "
                    "with Z. A second sentence about mechanism M follows.",
        }],
    }
    index = {p["paragraph_id"]: {
        "text": p["text"], "page": p.get("page"), "section": p.get("section")
    } for p in para["paragraphs"]}

    good = {
        "case_id": "case-x", "status": "partial",
        "nanopublications": [{
            "id": "np-1",
            "assertion": {
                "statement": "Drug X reduces biomarker Y in patients with Z.",
                "subject": {"label": "Drug X"}, "predicate": "reduces",
                "object": {"label": "biomarker Y"}, "polarity": "positive",
                "modifiers": {"condition": "in patients with Z"},
            },
            "evidence": {
                "quote": "Drug X significantly reduced biomarker Y in patients "
                         "with Z.",
                "offsets": [0, 62],
                "location": {"paragraph_id": "p-1", "section": "Results",
                             "page": 3, "kind": "text"},
                "minimality": "minimal_contiguous",
            },
            "provenance": {"source_id": "src-1", "evidence_type": "direct",
                           "support_type": "text_quote"},
            "confidence": {"level": "high", "basis": "direct_quote_exact"},
        }],
        "sources": [], "uncertainty": [], "change_records": [],
    }
    # compute correct offsets for the self-test quote
    q = good["nanopublications"][0]["evidence"]["quote"]
    good["nanopublications"][0]["evidence"]["offsets"] = [0, len(q)]
    errors, _w = check(good, index)
    assert errors == [], errors

    # over-broad: statement == whole paragraph -> 1 error
    bad = json.loads(json.dumps(good))
    bad["nanopublications"][0]["assertion"]["statement"] = para["paragraphs"][0]["text"]
    errors, _w = check(bad, index)
    assert len(errors) == 1 and any("over-broad" in e for e in errors), errors

    # quote not a fragment -> 1 error
    bad2 = json.loads(json.dumps(good))
    bad2["nanopublications"][0]["evidence"]["quote"] = "Drug X improved biomarker Y"
    errors, _w = check(bad2, index)
    assert len(errors) == 1 and any("not a fragment" in e for e in errors), errors

    # offsets mismatch -> 1 error
    bad3 = json.loads(json.dumps(good))
    bad3["nanopublications"][0]["evidence"]["offsets"] = [0, 10]
    errors, _w = check(bad3, index)
    assert len(errors) == 1 and any("does not match" in e for e in errors), errors

    # dangling paragraph_id -> 1 error
    bad4 = json.loads(json.dumps(good))
    bad4["nanopublications"][0]["evidence"]["location"]["paragraph_id"] = "p-9"
    errors, _w = check(bad4, index)
    assert len(errors) == 1, errors

    # minimality contradiction (red-specific)
    contra = json.loads(json.dumps(good))
    contra["nanopublications"][0]["evidence"]["quote"] = \
        para["paragraphs"][0]["text"]
    contra["nanopublications"][0]["evidence"]["offsets"] = None
    contra["nanopublications"][0]["evidence"]["minimality"] = \
        "minimal_contiguous"
    errors, _w = check(contra, index)
    assert any("contradiction" in e for e in errors), errors

    print("self-test PASS: evidence_align.py (red superset: minimality "
          "contradiction + quote/offsets/granularity/dangling paragraph)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
