#!/usr/bin/env python3
"""vocab_check.py — controlled relation-vocabulary gate (red candidate).

Every assertion.predicate must be a controlled relation token from
resources/vocabulary.json (or from the result's explicit top-level
`custom_predicates` override list). The goal is to make "关系类型错误 / 主体混淆"
and free-text relation drift *deterministically checkable*: an uncontrolled
predicate is a hard failure unless the Agent consciously declared it and
justified it in change_records.

Checks:
  * load vocabulary.json (path override with --vocab)
  * for every nanopublication, predicate in (vocab labels | custom_predicates)
  * report distinct-predicate coverage and any unused/custom relations
  * best-effort justification: each custom_predicates entry should be mentioned
    in a change_records entry (action or basis) — otherwise a warning, because
    an undeclared/undocumented relation hurts "追得回"

Exit code: 0 = all controlled, 1 = uncontrolled predicate(s), 2 = input error.
"""
import argparse
import json
import os
import sys


def default_vocab_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "resources", "vocabulary.json")


def load_vocab(path):
    with open(path, "r", encoding="utf-8") as fh:
        vocab = json.load(fh)
    if not isinstance(vocab, dict):
        raise ValueError("vocabulary.json root must be an object")
    preds = vocab.get("predicates")
    if not isinstance(preds, list) or not preds:
        raise ValueError("vocabulary.json must contain a non-empty predicates "
                         "list")
    labels = {}
    for p in preds:
        if not isinstance(p, dict) or not isinstance(p.get("label"), str) or \
                not p["label"].strip():
            raise ValueError("each predicate needs a non-empty label")
        labels[p["label"]] = p
    return vocab, labels


def _s(x):
    return isinstance(x, str) and bool(x.strip())


def check(result, vocab_labels):
    """Return (errors, warnings, stats) for a parsed result dict and a
    {label: entry} predicate map."""
    errors, warnings = [], []
    stats = {"predicates_used": {}, "uncontrolled": [], "custom": []}

    if not isinstance(result, dict):
        return ["result root must be a JSON object"], [], stats

    overrides = []
    cps = result.get("custom_predicates")
    if isinstance(cps, list):
        overrides = [c for c in cps if _s(c)]

    nps = result.get("nanopublications")
    if not isinstance(nps, list) or not nps:
        return ["nanopublications must be a non-empty list"], [], stats

    allowed = set(vocab_labels) | set(overrides)

    for i, np in enumerate(nps):
        where = "nanopublications[%d]" % i
        if not isinstance(np, dict):
            errors.append("%s: must be an object" % where)
            continue
        a = np.get("assertion")
        pred = a.get("predicate") if isinstance(a, dict) else None
        if not _s(pred):
            errors.append("%s: assertion.predicate missing" % where)
            continue
        stats["predicates_used"][pred] = stats["predicates_used"].get(pred, 0) + 1
        if pred not in allowed:
            errors.append("%s: uncontrolled predicate %r — not in vocabulary "
                          "and not declared in custom_predicates" % (where, pred))
            stats["uncontrolled"].append(pred)
        elif pred in overrides:
            if pred not in stats["custom"]:
                stats["custom"].append(pred)

    # override justification (best-effort): look for the token in change_records
    change_text = ""
    crs = result.get("change_records")
    if isinstance(crs, list):
        for cr in crs:
            if isinstance(cr, dict):
                change_text += " " + str(cr.get("action") or "") + " " + \
                    str(cr.get("basis") or "")
    for pred in overrides:
        if pred not in change_text:
            warnings.append("custom predicate %r is not mentioned in "
                            "change_records — document why it is needed"
                            % pred)

    # vocabulary coverage note
    used = set(stats["predicates_used"])
    stats["distinct_predicates"] = len(used)
    stats["vocab_size"] = len(vocab_labels)
    stats["custom_used"] = list(used & set(overrides))
    return errors, warnings, stats


def main(argv):
    ap = argparse.ArgumentParser(
        description="Controlled relation-vocabulary gate for nanopublication "
                    "result.json (red candidate).")
    ap.add_argument("result_json", nargs="?", default="-",
                    help="path to result.json, or '-' for stdin (default: -)")
    ap.add_argument("--vocab", default=None,
                    help="path to vocabulary.json (default: "
                         "<script_dir>/../resources/vocabulary.json)")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    vocab_path = args.vocab or default_vocab_path()
    try:
        with open(args.result_json if args.result_json != "-" else "/dev/stdin",
                  "r", encoding="utf-8") as fh:
            raw = fh.read()
        result = json.loads(raw)
        _vocab, labels = load_vocab(vocab_path)
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    errors, warnings, stats = check(result, labels)
    for w in warnings:
        print("WARN: %s" % w)
    if stats.get("distinct_predicates") is not None:
        print("INFO: %d distinct predicate(s) used; vocabulary has %d term(s)"
              % (stats["distinct_predicates"], stats["vocab_size"]))
    if stats.get("custom_used"):
        print("INFO: custom predicate(s) used: %s"
              % ", ".join(sorted(stats["custom_used"])))
    if errors:
        print("FAIL: %d uncontrolled predicate(s)" % len(errors))
        for e in errors:
            print("  - %s" % e)
        return 1
    print("PASS: all predicates are controlled (vocabulary or declared "
          "custom_predicates)")
    return 0


def _self_test():
    vocab = {
        "vocab_id": "test-vocab", "version": "1.0",
        "namespace": "http://www.nanopub.org/nschema#",
        "predicates": [
            {"label": "increases", "category": "causal", "inverse": "decreases",
             "definition": "raises"},
            {"label": "reduces", "category": "causal", "inverse": "increases",
             "definition": "lowers"},
        ],
    }
    labels = {p["label"]: p for p in vocab["predicates"]}
    good = {
        "case_id": "case-x", "status": "partial", "custom_predicates": [],
        "nanopublications": [
            {"id": "np-1",
             "assertion": {"statement": "A increases B", "predicate": "increases",
                           "subject": {"label": "A"}, "object": {"label": "B"}}}],
        "sources": [], "uncertainty": [], "change_records": [],
    }
    errors, warnings, stats = check(good, labels)
    assert errors == [], errors
    assert stats["distinct_predicates"] == 1

    # uncontrolled predicate -> 1 error
    bad = json.loads(json.dumps(good))
    bad["nanopublications"][0]["assertion"]["predicate"] = "makes_better"
    errors, _w, stats = check(bad, labels)
    assert len(errors) == 1 and "uncontrolled" in errors[0], errors

    # declared override, no justification -> warning only, 0 errors
    bad2 = json.loads(json.dumps(good))
    bad2["nanopublications"][0]["assertion"]["predicate"] = "makes_better"
    bad2["custom_predicates"] = ["makes_better"]
    errors, warnings, _s = check(bad2, labels)
    assert errors == [], errors
    assert any("not mentioned in change_records" in w for w in warnings)

    # declared override with justification -> clean
    bad3 = json.loads(json.dumps(bad2))
    bad3["change_records"] = [{"step": "vocab", "action": "use makes_better",
                               "basis": "no controlled term fits"}]
    errors, warnings, _s = check(bad3, labels)
    assert errors == [] and warnings == [], (errors, warnings)

    print("self-test PASS: vocab_check.py (controlled/uncontrolled/override/"
          "justification/coverage stats)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
