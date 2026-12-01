#!/usr/bin/env python3
"""verify_roundtrip.py — extraction completeness vs original page text, plus
anchor re-check ("核得回" / round-trip verification).

Checks two things:
  A. anchors: every parsed item in result.json points to a page within range
     (and, when present, a numeric region); reports pages with no anchor.
  B. coverage: if a raw per-page text dump ({"<page>": "text..."}) and the
     normalized block JSONL are supplied, this computes, per page, the fraction
     of raw word tokens recovered in the blocks (order-independent multiset).
     A page below `--coverage-min` is flagged — but this is a WARNING, not a
     hard failure, because scanned pages legitimately have no text layer
     (see document.text_layer / document.ocr_used).

Output is a verification report JSON (also printed as a summary). Exit code:
0 = verification completed (findings are recorded in the report), 2 = input
error. Use --self-test for a self-contained check. Stdlib only.
"""
import argparse
import collections
import json
import re
import sys

MAIN_FIELDS = ["paragraphs", "sections", "tables", "figures", "formulas",
               "references", "footnotes", "headers_footers"]


def _tokens(text):
    return re.findall(r"[^\W_]+", (text or "").lower(), flags=re.UNICODE)


def anchor_check(result, page_count):
    violations, covered = [], set()
    items = 0
    for field in MAIN_FIELDS:
        for i, item in enumerate(result.get(field) or []):
            if not isinstance(item, dict):
                violations.append("%s[%d]: not an object" % (field, i))
                continue
            items += 1
            src = item.get("source")
            if not isinstance(src, dict):
                violations.append("%s[%d]: missing source" % (field, i))
                continue
            page = src.get("page")
            if not isinstance(page, int) or page < 1:
                violations.append("%s[%d]: invalid source.page %r"
                                  % (field, i, page))
                continue
            if page > page_count:
                violations.append("%s[%d]: source.page %d > page_count %d"
                                  % (field, i, page, page_count))
                continue
            covered.add(page)
            region = src.get("region")
            if region is not None and (not isinstance(region, (list, tuple))
                                       or len(region) != 4):
                violations.append("%s[%d]: bad region %r" % (field, i, region))
    missing = [p for p in range(1, page_count + 1) if p not in covered]
    return {
        "violations": violations,
        "anchored_items": items,
        "pages_covered": sorted(covered),
        "pages_without_anchor": missing,
        "ok": not violations,
    }


def coverage_check(raw_text, blocks, coverage_min):
    raw_by_page = collections.defaultdict(str)
    for k, v in (raw_text or {}).items():
        try:
            page = int(k)
        except (TypeError, ValueError):
            continue
        raw_by_page[page] += " " + str(v)
    block_by_page = collections.defaultdict(list)
    for b in blocks:
        block_by_page[int(b["page"])].append(b.get("text", ""))

    rows = []
    for page in sorted(raw_by_page):
        raw_counter = collections.Counter(_tokens(raw_by_page[page]))
        block_counter = collections.Counter()
        for t in block_by_page.get(page, []):
            block_counter.update(_tokens(t))
        total = sum(raw_counter.values())
        matched = sum(min(raw_counter[t], block_counter[t]) for t in raw_counter)
        ratio = (matched / total) if total else 1.0
        rows.append({"page": page, "raw_tokens": total,
                     "recovered_tokens": matched, "ratio": round(ratio, 4),
                     "ok": ratio >= coverage_min})
    return rows


def main(argv):
    ap = argparse.ArgumentParser(
        description="Round-trip verification: anchors + text coverage.")
    ap.add_argument("result_json", nargs="?", default="-",
                    help="path to result.json, or '-' for stdin (default: -)")
    ap.add_argument("--blocks", default=None,
                    help="normalized block JSONL for coverage check")
    ap.add_argument("--raw-text", default=None,
                    help='JSON {"<page>": "raw text..."} dump for coverage')
    ap.add_argument("--page-count", type=int, default=None,
                    help="override document.pages")
    ap.add_argument("--coverage-min", type=float, default=0.85,
                    help="coverage ratio below which a page is flagged "
                         "(default: 0.85)")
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
        raw_text = None
        if args.raw_text:
            with open(args.raw_text, "r", encoding="utf-8") as fh:
                raw_text = json.load(fh)
        blocks = None
        if args.blocks:
            blocks = []
            with open(args.blocks, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line:
                        blocks.append(json.loads(line))
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    doc = result.get("document") if isinstance(result, dict) else None
    page_count = args.page_count
    if page_count is None and isinstance(doc, dict):
        page_count = doc.get("pages")
    if not isinstance(page_count, int) or page_count < 1:
        print("INPUT ERROR: no valid page count (set --page-count or "
              "document.pages)", file=sys.stderr)
        return 2

    ac = anchor_check(result, page_count)
    cov = coverage_check(raw_text, blocks, args.coverage_min) if (
        raw_text is not None and blocks is not None) else None
    low_pages = [r["page"] for r in (cov or []) if not r["ok"]]
    report = {
        "case_id": result.get("case_id"),
        "page_count": page_count,
        "anchor_check": ac,
        "coverage": cov,
        "coverage_min": args.coverage_min,
        "coverage_pages_flagged": low_pages,
        "warnings": [],
    }
    if ac["pages_without_anchor"]:
        report["warnings"].append(
            "pages with no anchored content: %s" % ac["pages_without_anchor"])
    if low_pages:
        report["warnings"].append(
            "pages below coverage min: %s (verify text_layer/ocr flags)"
            % low_pages)

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("SUMMARY: anchors %s; %d violation(s); coverage flagged pages %s"
          % ("OK" if ac["ok"] else "VIOLATIONS", len(ac["violations"]),
             low_pages or "[]"), file=sys.stderr)
    return 0


def _self_test():
    result = {
        "case_id": "case-x",
        "document": {"pages": 2, "text_layer": True, "ocr_used": False},
        "paragraphs": [
            {"id": "p-1", "text": "alpha beta", "source": {"page": 1,
                                                           "region": [1, 2, 3, 4]}},
        ],
        "sources": [], "uncertainty": [], "change_records": [],
    }
    ac = anchor_check(result, 2)
    assert ac["ok"] and ac["anchored_items"] == 1, ac

    bad = json.loads(json.dumps(result))
    bad["paragraphs"][0]["source"]["page"] = 9
    ac2 = anchor_check(bad, 2)
    assert not ac2["ok"] and len(ac2["violations"]) == 1, ac2

    raw_text = {"1": "alpha beta gamma delta", "2": "nothing here"}
    blocks = [{"page": 1, "text": "alpha beta"}, {"page": 2, "text": ""}]
    cov = coverage_check(raw_text, blocks, 0.5)
    assert cov[0]["ratio"] == 0.5, cov  # 2 of 4 tokens recovered
    assert cov[1]["ratio"] == 0.0, cov
    assert cov[0]["ok"] and not cov[1]["ok"], cov

    print("self-test PASS: verify_roundtrip.py (anchors + coverage)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
