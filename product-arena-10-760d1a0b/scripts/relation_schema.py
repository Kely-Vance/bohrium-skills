#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic gate for relation direction / type / evidence-level discipline.

Enforces the "连得对" rules:
  * comparison, causal, support, contradiction, taxonomy relations must be
    direct or reported claims (never inferred / co-occurrence);
  * co_occurs_with must stay weak (inferred / co_occurrence), never direct;
  * polarity must match the relation direction (outperforms -> positive, ...);
  * comparison / causal / support / contradiction edges must carry an explicit
    condition (scope) so two papers' results are not synthesized into one claim.

Exit codes: 0 = pass, 1 = violations found, 2 = input error.
"""
import argparse
import json
import sys

from graph_schema import load_document, RELATIONS, EVIDENCE_LEVELS, POLARITIES

DIRECT_OR_REPORTED = {"outperforms", "underperforms", "causes", "contradicts",
                      "supports", "is_a", "part_of"}
WEAK_ONLY = {"co_occurs_with"}
CONDITION_REQUIRED = {"outperforms", "underperforms", "compares", "equals",
                      "supports", "contradicts", "causes"}
POLARITY_REQUIRED = {"outperforms": "positive", "underperforms": "negative",
                     "contradicts": "negative"}


def _nonempty(v):
    return isinstance(v, str) and bool(v.strip())


def check(doc):
    problems = []
    warnings = []
    edges = doc.get("edges", [])
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        eid = edge.get("id", "?")
        rel = edge.get("relation")
        level = edge.get("evidence_level")
        polarity = edge.get("polarity")

        if rel in WEAK_ONLY and level in ("direct", "reported"):
            problems.append(
                "edge %s: relation %r must not be labelled evidence_level=%r "
                "(co-occurrence is not direct evidence)" % (eid, rel, level))
        if rel in DIRECT_OR_REPORTED and level in ("inferred", "co_occurrence"):
            problems.append(
                "edge %s: relation %r requires evidence_level direct|reported, "
                "got %r (do not turn paraphrase/speculation into a direct claim)"
                % (eid, rel, level))
        if rel in POLARITY_REQUIRED and polarity != POLARITY_REQUIRED[rel]:
            problems.append(
                "edge %s: relation %r requires polarity %r, got %r"
                % (eid, rel, POLARITY_REQUIRED[rel], polarity))
        if rel in CONDITION_REQUIRED and not _nonempty(edge.get("condition")):
            problems.append(
                "edge %s: relation %r requires an explicit condition/scope "
                "(benchmark, cohort, dataset, condition...)" % (eid, rel))
        if edge.get("source") == edge.get("target") and rel in CONDITION_REQUIRED:
            warnings.append(
                "edge %s: comparison/causal self-loop; double-check direction" % eid)
    return problems, warnings


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Relation direction/type/evidence discipline gate for a graph")
    ap.add_argument("result_json", nargs="?", help="path to result.json / graph.json")
    ap.add_argument("--self-test", action="store_true", help="run built-in self test")
    args = ap.parse_args(argv)

    if args.self_test:
        ok = self_test()
        sys.exit(0 if ok else 1)
    if not args.result_json:
        ap.error("result_json is required (or use --self-test)")
    try:
        doc = load_document(args.result_json)
    except Exception as exc:  # noqa: BLE001
        print("ERROR: cannot read document: %s" % exc, file=sys.stderr)
        return 2
    problems, warnings = check(doc)
    for w in warnings:
        print("WARN: %s" % w)
    if problems:
        for p in problems:
            print("VIOLATION: %s" % p)
        print("FAIL: %d relation-discipline violation(s)" % len(problems))
        return 1
    print("PASS: relation direction/type/evidence discipline satisfied")
    return 0


def self_test():
    good = {"edges": [
        {"id": "e1", "source": "n1", "target": "n2", "relation": "outperforms",
         "polarity": "positive", "evidence_level": "direct",
         "condition": "on the GLUE benchmark",
         "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "x"}]},
        {"id": "e2", "source": "n1", "target": "n2", "relation": "co_occurs_with",
         "polarity": "neutral", "evidence_level": "co_occurrence", "condition": None,
         "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "x"}]},
    ]}
    problems, _ = check(good)
    bad = {"edges": [
        {"id": "e1", "source": "n1", "target": "n2", "relation": "co_occurs_with",
         "polarity": "neutral", "evidence_level": "direct", "condition": None,
         "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "x"}]},
        {"id": "e2", "source": "n1", "target": "n2", "relation": "outperforms",
         "polarity": "negative", "evidence_level": "inferred", "condition": "",
         "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "x"}]},
    ]}
    bad_problems, _ = check(bad)
    ok = (problems == [] and len(bad_problems) >= 3 and
          any("co-occurrence is not direct" in p for p in bad_problems) and
          any("requires polarity" in p and "positive" in p for p in bad_problems))
    print("self-test relation_schema: %s (good=%d problems, bad=%d detected)"
          % ("OK" if ok else "FAIL", len(problems), len(bad_problems)))
    return ok


if __name__ == "__main__":
    sys.exit(main())
