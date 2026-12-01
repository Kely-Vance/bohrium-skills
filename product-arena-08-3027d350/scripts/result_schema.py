#!/usr/bin/env python3
"""result_schema.py — strict schema + anchor validation for the red-candidate
reading-parsing result.json (superset of the blue schema_check).

Checks:
  * required top-level keys and status enum
  * document descriptor (pages, text_layer, ocr_used)
  * at least one main content field (paragraphs/sections/tables/figures/
    formulas/references/footnotes)
  * every structural item has id + source anchor (page>=1, numeric region)
  * page anchors do not exceed document.pages
  * sources / uncertainty / change_records are lists of objects with the
    expected keys (loose: extra keys are allowed)
  * optional `verification` and `layout` blocks are objects if present
  * honest-status consistency: status=failed/partial should carry uncertainty

Exit code: 0 = valid, 1 = violations, 2 = input error. Use --self-test.
"""
import argparse
import json
import sys

MAIN_FIELDS = ["paragraphs", "sections", "tables", "figures", "formulas",
               "references", "footnotes"]
STATUSES = {"success", "partial", "failed"}
REQUIRED_TOP = ["case_id", "status", "document", "sources", "uncertainty",
                "change_records"]


def _str(x):
    return isinstance(x, str) and bool(x.strip())


def _src_ok(src, errors, where, page_limit=None):
    if not isinstance(src, dict):
        errors.append("%s: source must be an object" % where)
        return
    page = src.get("page")
    if not isinstance(page, int) or page < 1:
        errors.append("%s: source.page must be int >= 1 (got %r)"
                      % (where, page))
    elif page_limit is not None and page > page_limit:
        errors.append("%s: source.page %d > document.pages %d"
                      % (where, page, page_limit))
    region = src.get("region")
    if region is not None:
        if (not isinstance(region, (list, tuple)) or len(region) != 4
                or not all(isinstance(v, (int, float)) for v in region)):
            errors.append("%s: source.region must be numeric [x0,y0,x1,y1]"
                          % where)
        elif region[2] <= region[0] or region[3] <= region[1]:
            errors.append("%s: source.region inverted %r" % (where, region))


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

    doc = result.get("document")
    pages = None
    if not isinstance(doc, dict):
        errors.append("document must be an object")
    else:
        pages = doc.get("pages")
        if not isinstance(pages, int) or pages < 1:
            errors.append("document.pages must be int >= 1")
        for opt in ("text_layer", "ocr_used"):
            if opt in doc and not isinstance(doc[opt], bool):
                errors.append("document.%s must be boolean" % opt)

    for lst in ("sources", "uncertainty", "change_records"):
        if lst in result and not isinstance(result[lst], list):
            errors.append("%s must be a list" % lst)

    present = [f for f in MAIN_FIELDS if result.get(f) is not None]
    if not present:
        errors.append("no main content field present")

    for field in present:
        items = result.get(field)
        if not isinstance(items, list):
            errors.append("%s must be a list" % field)
            continue
        for i, item in enumerate(items):
            where = "%s[%d]" % (field, i)
            if not isinstance(item, dict):
                errors.append("%s: not an object" % where)
                continue
            if not _str(item.get("id")):
                errors.append("%s: missing id" % where)
            src = item.get("source")
            if src is None:
                errors.append("%s: missing source anchor" % where)
            else:
                _src_ok(src, errors, where, page_limit=pages)
            if field == "paragraphs" and not _str(item.get("text")):
                errors.append("%s: text must be non-empty" % where)
            if field == "tables" and not (
                    isinstance(item.get("matrix"), list)
                    or _str(item.get("markdown")) or _str(item.get("html"))):
                errors.append("%s: tables need matrix/markdown/html" % where)
            if field == "formulas" and not (_str(item.get("latex"))
                                            or _str(item.get("text"))):
                errors.append("%s: formulas need latex or text" % where)

    # auxiliary lists: entries must be objects (loose key checks)
    for lst, need_key in (("sources", "what"), ("uncertainty", "item"),
                          ("change_records", "step")):
        entries = result.get(lst) or []
        for i, e in enumerate(entries):
            if not isinstance(e, dict):
                errors.append("%s[%d]: must be an object" % (lst, i))
            elif need_key and not _str(e.get(need_key)):
                errors.append("%s[%d]: missing '%s'" % (lst, i, need_key))

    for opt_block in ("verification", "layout"):
        if opt_block in result and not isinstance(result[opt_block], dict):
            errors.append("%s must be an object" % opt_block)

    if result.get("status") in ("failed", "partial") and not result.get("uncertainty"):
        warnings.append("status=%s should carry non-empty uncertainty"
                        % result.get("status"))
    return errors, warnings


def main(argv):
    ap = argparse.ArgumentParser(
        description="Strict schema + anchor validation for result.json.")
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
    print("VALID: result.json satisfies the red-candidate contract")
    return 0


def _self_test():
    def ok(r, expect=0):
        errors, _w = validate(r)
        assert len(errors) == expect, (expect, errors)

    good = {
        "case_id": "case-x",
        "status": "partial",
        "document": {"file": "p.pdf", "pages": 2, "text_layer": True,
                     "ocr_used": False},
        "paragraphs": [{"id": "p-1", "text": "text",
                        "source": {"page": 1, "region": [1, 2, 3, 4]}}],
        "sources": [{"what": "x", "page": 1, "region": [1, 2, 3, 4]}],
        "uncertainty": [{"item": "eq1", "reason": "subscript ambiguous"}],
        "change_records": [{"step": "parse", "action": "extract"}],
        "verification": {"coverage": []},
        "layout": {"pages": []},
    }
    ok(good)
    bad = json.loads(json.dumps(good))
    bad["paragraphs"][0].pop("source")
    ok(bad, 1)
    bad2 = json.loads(json.dumps(good))
    bad2["status"] = "maybe"
    ok(bad2, 1)
    bad3 = json.loads(json.dumps(good))
    bad3["uncertainty"] = [{"reason": "missing item key"}]
    ok(bad3, 1)
    bad4 = json.loads(json.dumps(good))
    bad4["paragraphs"][0]["source"]["page"] = 5
    ok(bad4, 1)
    print("self-test PASS: result_schema.py (strict schema + anchors)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
