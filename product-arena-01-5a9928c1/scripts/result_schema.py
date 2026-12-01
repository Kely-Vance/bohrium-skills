#!/usr/bin/env python3
"""result_schema.py — strict schema + anchor validation for the translation
result.json (red-candidate).

Checks:
  * required top-level fields and status enum
  * translation block with paragraphs; each paragraph has id / non-empty source
    / target (or explicit uncertain flag) / source_location.page >= 1
  * glossary entries have id + unique non-empty source + non-empty target
  * optional formulas / citations / title / abstract blocks are well-formed
  * optional document.pages bounds all page anchors
  * optional verification rates are numbers in [0, 1]
  * sources / uncertainty / change_records are lists of objects
  * honest status: partial/failed should carry non-empty uncertainty

Exit code: 0 = valid, 1 = violations, 2 = input error. Use --self-test.
"""
import argparse
import json
import sys

STATUSES = {"success", "partial", "failed"}
REQUIRED_TOP = ["case_id", "status", "translation", "glossary", "sources",
                "uncertainty", "change_records"]


def _str(x):
    return isinstance(x, str) and bool(x.strip())


def _num01(x):
    return isinstance(x, (int, float)) and 0.0 <= float(x) <= 1.0


def validate(result):
    errors, warnings = [], []
    if not isinstance(result, dict):
        return ["result root must be a JSON object"], []
    for k in REQUIRED_TOP:
        if k not in result:
            errors.append("missing top-level field: %s" % k)
    if "status" in result and result["status"] not in STATUSES:
        errors.append("status must be in %s" % sorted(STATUSES))
    if "case_id" in result and not _str(result.get("case_id")):
        errors.append("case_id must be a non-empty string")

    pages = None
    doc = result.get("document")
    if doc is not None:
        if not isinstance(doc, dict):
            errors.append("document must be an object")
        else:
            pages = doc.get("pages")
            if pages is not None and (not isinstance(pages, int)
                                      or pages < 1):
                errors.append("document.pages must be int >= 1")

    trans = result.get("translation")
    paras = None
    if not isinstance(trans, dict):
        errors.append("translation must be an object")
    else:
        for key in ("source_language", "target_language"):
            if not _str(trans.get(key)):
                errors.append("translation.%s must be a non-empty string" % key)
        paras = trans.get("paragraphs")
        if not isinstance(paras, list) or not paras:
            errors.append("translation.paragraphs must be a non-empty list")
        for block in ("title", "abstract"):
            b = trans.get(block)
            if b is not None and (not isinstance(b, dict) or
                                  not _str(b.get("source")) or
                                  not _str(b.get("target"))):
                errors.append("translation.%s needs source+target strings"
                              % block)

    if isinstance(paras, list):
        for i, p in enumerate(paras):
            where = "translation.paragraphs[%d]" % i
            if not isinstance(p, dict):
                errors.append("%s: not an object" % where)
                continue
            if not _str(p.get("id")):
                errors.append("%s: missing id" % where)
            if not _str(p.get("source")):
                errors.append("%s: source must be non-empty" % where)
            uncertain = bool(p.get("uncertain")) or bool(
                p.get("uncertainty_note"))
            if not _str(p.get("target")) and not uncertain:
                errors.append("%s: target empty but not flagged uncertain"
                              % where)
            loc = p.get("source_location")
            if not isinstance(loc, dict) or not isinstance(loc.get("page"),
                                                           int) \
                    or loc.get("page") < 1:
                errors.append("%s: source_location.page must be int >= 1"
                              % where)
            elif pages is not None and loc.get("page") > pages:
                errors.append("%s: source_location.page %s > document.pages %s"
                              % (where, loc.get("page"), pages))
            region = (loc or {}).get("region")
            if region is not None and (not isinstance(region, (list, tuple))
                                       or len(region) != 4 or not all(
                    isinstance(v, (int, float)) for v in region)):
                errors.append("%s: source_location.region must be numeric "
                              "[x0,y0,x1,y1]" % where)
            tu = p.get("terms_used")
            if tu is not None and (not isinstance(tu, list) or
                                   not all(isinstance(x, str) for x in tu)):
                errors.append("%s: terms_used must be a list of strings"
                              % where)

    glossary = result.get("glossary")
    if not isinstance(glossary, list) or not glossary:
        errors.append("glossary must be a non-empty list")
    else:
        srcs = {}
        for i, g in enumerate(glossary):
            where = "glossary[%d]" % i
            if not isinstance(g, dict):
                errors.append("%s: not an object" % where)
                continue
            if not _str(g.get("id")):
                errors.append("%s: missing id" % where)
            if not _str(g.get("source")):
                errors.append("%s: source must be non-empty" % where)
            if not _str(g.get("target")):
                errors.append("%s: target must be non-empty" % where)
            src = (g.get("source") or "").strip()
            if src:
                srcs.setdefault(src, []).append(i)
        for src, idxs in srcs.items():
            if len(idxs) > 1:
                errors.append("glossary source %r duplicated at %s"
                              % (src, idxs))

    formulas = trans.get("formulas") if isinstance(trans, dict) else None
    if formulas is not None:
        if not isinstance(formulas, list):
            errors.append("translation.formulas must be a list")
        else:
            for i, f in enumerate(formulas):
                if not isinstance(f, dict) or not _str(f.get("id")) or \
                        not (_str(f.get("source")) or _str(f.get("latex"))):
                    errors.append("translation.formulas[%d]: needs id and "
                                  "source or latex" % i)

    citations = trans.get("citations") if isinstance(trans, dict) else None
    if citations is not None:
        if not isinstance(citations, list):
            errors.append("translation.citations must be a list")
        else:
            for i, c in enumerate(citations):
                if not isinstance(c, dict) or not _str(c.get("marker")):
                    errors.append("translation.citations[%d]: needs marker"
                                  % i)

    verif = result.get("verification")
    if verif is not None:
        if not isinstance(verif, dict):
            errors.append("verification must be an object")
        else:
            for k in ("term_consistency_rate", "paragraph_alignment_rate",
                      "protected_token_rate"):
                if k in verif and verif[k] is not None and not _num01(verif[k]):
                    errors.append("verification.%s must be a number in [0,1]"
                                  % k)

    for lst, need_key in (("sources", "what"), ("uncertainty", "item"),
                          ("change_records", "step")):
        entries = result.get(lst)
        if entries is None:
            continue
        if not isinstance(entries, list):
            errors.append("%s must be a list" % lst)
            continue
        for i, e in enumerate(entries):
            if not isinstance(e, dict):
                errors.append("%s[%d]: must be an object" % (lst, i))
            elif need_key and not _str(e.get(need_key)):
                errors.append("%s[%d]: missing '%s'" % (lst, i, need_key))

    if result.get("status") in ("failed", "partial") and \
            not result.get("uncertainty"):
        warnings.append("status=%s should carry non-empty uncertainty"
                        % result.get("status"))
    return errors, warnings


def main(argv):
    ap = argparse.ArgumentParser(
        description="Strict schema + anchor validation for translation "
                    "result.json.")
    ap.add_argument("result_json", nargs="?", default="-",
                    help="path to result.json, or '-' for stdin (default: -)")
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
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    errors, warnings = validate(result)
    for w in warnings:
        print("WARN: %s" % w)
    if errors:
        print("INVALID: %d violation(s)" % len(errors))
        for e in errors:
            print("  - %s" % e)
        return 1
    print("VALID: result.json satisfies the red-candidate translation contract")
    return 0


def _self_test():
    def ok(r, expect=0):
        errors, _w = validate(r)
        assert len(errors) == expect, (expect, errors)

    good = {
        "case_id": "case-x",
        "status": "partial",
        "document": {"file": "p.pdf", "pages": 2},
        "translation": {
            "source_language": "en", "target_language": "zh-CN",
            "paragraphs": [
                {"id": "p-1", "source": "A", "target": "甲",
                 "source_location": {"page": 1}},
            ],
        },
        "glossary": [{"id": "t-1", "source": "A", "target": "甲"}],
        "sources": [{"what": "x", "page": 1}],
        "uncertainty": [{"item": "x", "reason": "demo"}],
        "change_records": [{"step": "t", "action": "a"}],
        "verification": {"term_consistency_rate": 1.0,
                         "paragraph_alignment_rate": 1.0,
                         "protected_token_rate": 1.0},
    }
    ok(good)

    bad = json.loads(json.dumps(good))
    bad.pop("sources")
    ok(bad, 1)

    bad2 = json.loads(json.dumps(good))
    bad2["status"] = "maybe"
    ok(bad2, 1)

    bad3 = json.loads(json.dumps(good))
    bad3["translation"]["paragraphs"][0].pop("source_location")
    ok(bad3, 1)

    bad4 = json.loads(json.dumps(good))
    bad4["glossary"].append({"id": "t-2", "source": "A", "target": "乙"})
    ok(bad4, 1)

    bad5 = json.loads(json.dumps(good))
    bad5["verification"]["protected_token_rate"] = 2.0
    ok(bad5, 1)

    print("self-test PASS: result_schema.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
