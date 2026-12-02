#!/usr/bin/env python3
"""term_sweep.py — full-text glossary execution sweep for a literature
translation (red-candidate, superset of blue term_consistency).

Computes:
  * term_consistency_rate = (occurrences - missed) / occurrences, where an
    occurrence of a locked source term in a paragraph's source is "missed" only
    if the paragraph's translation contains neither the locked target nor the
    verbatim source term and the paragraph is not flagged uncertain
  * conflicts (one source -> two targets) and over-merge (two sources -> one
    target) warnings
  * claimed-but-missing: paragraph.terms_used references that don't resolve or
    whose locked target does not actually appear in the translation
  * with --source source.json, cross-checks glossary coverage against
    high-frequency candidate terms (via glossary_build) to surface terms that
    occur repeatedly in the source but are not locked in the glossary

Exit code: 0 = rate >= --min-rate and no conflicts/claimed-missing,
           1 = issues found, 2 = input error. Use --self-test.
"""
import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glossary_build  # noqa: E402


def _norm(s):
    return re.sub(r"\s+", " ", str(s).lower()).strip()


def _substr(needle, haystack):
    return bool(needle) and _norm(needle) in _norm(haystack)


def _term_pattern(term):
    parts = []
    for tok in term.strip().split():
        parts.append(re.escape(tok).replace(r"\-", r"[\s\-]"))
    inner = r"[\s\-]+".join(parts)
    if term[:1].isalnum() and term[-1:].isalnum():
        return r"(?<![A-Za-z0-9])" + inner + r"(?![A-Za-z0-9])"
    return inner


def sweep(result, source=None, min_freq=2):
    glossary = result.get("glossary") or []
    trans = result.get("translation") or {}
    paras = trans.get("paragraphs") or [] if isinstance(trans, dict) else []
    paras = [p for p in paras if isinstance(p, dict)]

    report = {
        "term_consistency_rate": 1.0,
        "total_occurrences": 0,
        "executed": 0, "kept_verbatim": 0, "flagged": 0, "missed": 0,
        "conflicts": [], "overmerged": [], "per_term": [],
        "claimed_but_missing": [], "uncovered_candidates": [],
    }

    entries = [g for g in glossary if isinstance(g, dict)]
    seen_src, seen_tgt = {}, {}
    for g in entries:
        src = (g.get("source") or "").strip()
        tgt = (g.get("target") or "").strip()
        if not src or not tgt:
            report["conflicts"].append(
                {"id": g.get("id"), "issue": "empty source or target"})
            continue
        seen_src.setdefault(src, []).append((g.get("id"), tgt))
        seen_tgt.setdefault(tgt, []).append((g.get("id"), src))

    for src, lst in seen_src.items():
        tgts = sorted({t for (_i, t) in lst})
        if len(tgts) > 1:
            report["conflicts"].append({"source": src, "targets": tgts})
    for tgt, lst in seen_tgt.items():
        srcs = sorted({s for (_i, s) in lst})
        if len(srcs) > 1:
            report["overmerged"].append({"target": tgt, "sources": srcs})

    gids = {g.get("id") for g in entries if g.get("id")}
    g_by_id = {g.get("id"): g for g in entries if g.get("id")}

    for p in paras:
        for tid in (p.get("terms_used") or []):
            if tid not in gids:
                report["claimed_but_missing"].append(
                    {"paragraph": p.get("id"), "term": tid,
                     "issue": "unknown glossary id"})
            elif not _substr((g_by_id[tid].get("target") or "").strip(),
                             p.get("target") or ""):
                report["claimed_but_missing"].append(
                    {"paragraph": p.get("id"), "term": tid,
                     "issue": "locked target not found in translation"})

    for g in entries:
        src = (g.get("source") or "").strip()
        tgt = (g.get("target") or "").strip()
        if not src:
            continue
        rx = re.compile(_term_pattern(src), re.IGNORECASE)
        occ = executed = kept = flagged = missed = 0
        miss_locs = []
        for p in paras:
            text = p.get("source") or ""
            target = p.get("target") or ""
            if not text:
                continue
            n = len(rx.findall(text))
            if n == 0:
                continue
            occ += n
            uncertain = bool(p.get("uncertain")) or \
                bool(p.get("uncertainty_note"))
            if _substr(tgt, target):
                executed += n
            elif _substr(src, target):
                kept += n
            elif uncertain:
                flagged += n
            else:
                missed += n
                miss_locs.append(p.get("id"))
        report["total_occurrences"] += occ
        report["executed"] += executed
        report["kept_verbatim"] += kept
        report["flagged"] += flagged
        report["missed"] += missed
        report["per_term"].append({
            "id": g.get("id"), "source": src, "target": tgt,
            "occurrences": occ, "executed": executed,
            "kept_verbatim": kept, "flagged": flagged, "missed": missed,
            "missed_locations": miss_locs,
        })

    total = report["total_occurrences"]
    report["term_consistency_rate"] = (
        (total - report["missed"]) / total if total else 1.0)

    if source is not None:
        locked = {e.get("source", "").strip().lower() for e in entries}
        locked.discard("")
        cands = glossary_build.build(source, min_freq=min_freq)
        report["uncovered_candidates"] = [
            {"source": c["source"], "pattern": c["pattern"],
             "frequency": c["frequency"]}
            for c in cands if c["source"].lower() not in locked][:20]

    return report


def main(argv):
    ap = argparse.ArgumentParser(
        description="Full-text glossary execution sweep for translation "
                    "result.json.")
    ap.add_argument("result_json", nargs="?", default="-",
                    help="path to result.json, or '-' for stdin (default: -)")
    ap.add_argument("--source", default=None,
                    help="optional source.json for glossary coverage check")
    ap.add_argument("--min-freq", type=int, default=2,
                    help="min frequency for coverage candidates (default 2)")
    ap.add_argument("--min-rate", type=float, default=0.95,
                    help="minimum term_consistency_rate to pass (default 0.95; "
                         "允许少量合法改写/变体，低于阈值才判失败)")
    ap.add_argument("--report", default=None,
                    help="write JSON report to this file (default: stdout)")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        if args.result_json == "-":
            raw = sys.stdin.read()
        else:
            with open(args.result_json, "r", encoding="utf-8") as fh:
                raw = fh.read()
        result = json.loads(raw)
        source = None
        if args.source:
            with open(args.source, "r", encoding="utf-8") as fh:
                source = json.loads(fh.read())
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    report = sweep(result, source=source, min_freq=args.min_freq)
    out = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(out + "\n")
        print("report written: %s" % args.report)
    else:
        print(out)

    issues = report["conflicts"] or report["claimed_but_missing"]
    if report["term_consistency_rate"] < args.min_rate or issues:
        print("FAIL: term_consistency_rate=%.3f conflicts=%d claimed_missing=%d"
              % (report["term_consistency_rate"], len(report["conflicts"]),
                 len(report["claimed_but_missing"])), file=sys.stderr)
        return 1
    print("PASS: term_consistency_rate=%.3f" % report["term_consistency_rate"],
          file=sys.stderr)
    return 0


def _self_test():
    def base():
        return {
            "case_id": "case-x", "status": "partial",
            "translation": {"paragraphs": [
                {"id": "p-1", "source": "The diffusion coefficient is large.",
                 "target": "扩散系数很大。", "terms_used": ["term-1"]},
                {"id": "p-2", "source": "A second diffusion coefficient value.",
                 "target": "第二个扩散系数值。", "terms_used": ["term-1"]},
            ]},
            "glossary": [
                {"id": "term-1", "source": "diffusion coefficient",
                 "target": "扩散系数", "domain": "物理"},
            ],
            "sources": [], "uncertainty": [], "change_records": [],
        }

    r = base()
    rep = sweep(r)
    assert rep["term_consistency_rate"] == 1.0 and rep["missed"] == 0, rep

    r2 = base()
    r2["translation"]["paragraphs"][1]["target"] = "第二个弥散系数值。"
    rep = sweep(r2)
    assert rep["missed"] == 1 and rep["term_consistency_rate"] == 0.5, rep

    r3 = base()
    r3["glossary"].append({"id": "term-2", "source": "diffusion coefficient",
                           "target": "弥散系数"})
    rep = sweep(r3)
    assert rep["conflicts"], rep

    # coverage cross-check with source.json
    source = {"file": "s.pdf", "pages": 1, "language": "en",
              "paragraphs": [
                  {"id": "p-1", "text": "The diffusion coefficient is large. "
                   "The reaction rate increases."},
                  {"id": "p-2", "text": "The diffusion coefficient again. "
                   "The reaction rate also increases."},
              ]}
    rep = sweep(base(), source=source, min_freq=2)
    uncovered = {c["source"] for c in rep["uncovered_candidates"]}
    assert "reaction rate" in uncovered, rep["uncovered_candidates"]

    print("self-test PASS: term_sweep.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
