#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Anchor coverage + locator-format self-check for the structured-notes result.json.

Deterministic, Python 3 standard library only. Focuses on the "找得回"
(retrievability) requirement: every key note must point back to the paper, and
the paper's substantive sections must actually be referenced by at least one
note so the note skeleton stays aligned with the paper ("对得上").

Severity rules:
  * errors   -> block finalization (exit code 1):
      - any note without an anchor
      - any anchor without a locator (page/paragraph/figure/table/quote)
      - any anchor whose section_id does not resolve to `structure`
      - key sections (role in method/results) with zero referencing notes
      - malformed page locator (must be like "3" or "3-4")
  * warnings -> advisory:
      - key sections role in {discussion, conclusion} with zero referencing notes
      - anchors missing a short verbatim quote (harder to re-find)
      - anchors missing a page number (coarser locator)

Exit codes: 0 = pass, 1 = errors found, 2 = usage/input error.
"""
import argparse
import json
import os
import re
import sys
import unicodedata

KEY_ERROR_ROLES = ("method", "results")
KEY_WARN_ROLES = ("discussion", "conclusion")
LOCATOR_KEYS = ("page", "paragraph", "figure", "table", "quote")
PAGE_RE = re.compile(r"^\d+(\s*[-–—]\s*\d+)?$")
QUOTE_MAX = 300


def _norm(s):
    return unicodedata.normalize("NFKC", str(s))


def _has_locator(anchor):
    if not isinstance(anchor, dict):
        return False
    for key in LOCATOR_KEYS:
        v = anchor.get(key)
        if v is None:
            continue
        if isinstance(v, str):
            if v.strip():
                return True
        elif isinstance(v, (int, float)):
            return True
    return False


def check(data):
    """Return (errors, warnings, coverage)."""
    errors = []
    warnings = []
    coverage = []

    structure = data.get("structure") if isinstance(data, dict) else None
    notes = data.get("notes") if isinstance(data, dict) else None
    if not isinstance(structure, list):
        errors.append("structure must be a non-empty list")
        return errors, warnings, coverage
    if not isinstance(notes, list):
        errors.append("notes must be a non-empty list")
        return errors, warnings, coverage

    section_ids = [s.get("section_id") for s in structure if isinstance(s, dict)]
    section_ids_set = set(section_ids)

    # per-section note coverage
    covered = {sid: [] for sid in section_ids_set}
    for i, note in enumerate(notes):
        where = "notes[%d]" % i
        if not isinstance(note, dict):
            continue
        nid = note.get("note_id")
        anchors = note.get("anchors")
        if not isinstance(anchors, list) or not anchors:
            errors.append("%s has no anchors (every key note must point back to the paper)" % where)
            continue
        for j, a in enumerate(anchors):
            aw = "%s.anchors[%d]" % (where, j)
            if not isinstance(a, dict):
                errors.append("%s must be an object" % aw)
                continue
            sid = a.get("section_id")
            if not isinstance(sid, str) or not sid.strip():
                errors.append("%s.section_id missing" % aw)
            elif sid not in section_ids_set:
                errors.append("%s.section_id '%s' does not resolve to structure" % (aw, sid))
            else:
                covered.setdefault(sid, []).append(nid)
            if not _has_locator(a):
                errors.append("%s has no locator (page/paragraph/figure/table/quote)" % aw)
            page = a.get("page")
            if page is not None:
                if isinstance(page, (int, float)):
                    page = str(int(page))
                if not isinstance(page, str) or not PAGE_RE.match(_norm(page).strip()):
                    errors.append("%s.page must be like '3' or '3-4'" % aw)
            else:
                warnings.append("%s.page missing; prefer an explicit page locator" % aw)
            quote = a.get("quote")
            if quote is None or (isinstance(quote, str) and not quote.strip()):
                warnings.append("%s.quote missing; add a short verbatim fragment" % aw)
            elif isinstance(quote, str) and len(quote) > QUOTE_MAX:
                warnings.append("%s.quote exceeds %d chars" % (aw, QUOTE_MAX))

    # section coverage against roles
    role_by_sid = {s.get("section_id"): s.get("role") for s in structure if isinstance(s, dict)}
    for sid in section_ids:
        if sid not in role_by_sid:
            continue
        role = role_by_sid[sid]
        n_refs = len(covered.get(sid, []))
        heading = next((s.get("heading") for s in structure if isinstance(s, dict) and s.get("section_id") == sid), sid)
        entry = {
            "section_id": sid,
            "heading": heading,
            "role": role,
            "covered": n_refs > 0,
            "note_count": n_refs,
            "note_ids": sorted(set(covered.get(sid, []))),
        }
        coverage.append(entry)
        if role in KEY_ERROR_ROLES and n_refs == 0:
            errors.append("key section %s (role=%s) is referenced by zero notes; the note skeleton is drifting from the paper" % (sid, role))
        elif role in KEY_WARN_ROLES and n_refs == 0:
            warnings.append("section %s (role=%s) is referenced by zero notes" % (sid, role))

    # coverage rate over the anchor-critical roles
    critical = [e for e in coverage if e["role"] in KEY_ERROR_ROLES + KEY_WARN_ROLES]
    covered_critical = [e for e in critical if e["covered"]]
    rate = (len(covered_critical) / len(critical)) if critical else 1.0

    return errors, warnings, {"coverage": coverage, "anchor_coverage_rate": rate}


def _valid_sample():
    return {
        "case_id": "demo-06",
        "structure": [
            {"section_id": "S1", "heading": "Introduction", "role": "introduction"},
            {"section_id": "S2", "heading": "Methods", "role": "method"},
            {"section_id": "S3", "heading": "Results", "role": "results"},
            {"section_id": "S4", "heading": "Discussion", "role": "discussion"},
            {"section_id": "S5", "heading": "Conclusion", "role": "conclusion"},
        ],
        "notes": [
            {"note_id": "N1", "type": "finding", "text": "X raises Y.",
             "anchors": [{"section_id": "S3", "page": "3", "table": "Table 1", "quote": "X raises Y"}]},
            {"note_id": "N2", "type": "method", "text": "regression",
             "anchors": [{"section_id": "S2", "page": "2", "quote": "we fit"}]},
            {"note_id": "N3", "type": "conclusion", "text": "X matters",
             "anchors": [{"section_id": "S5", "page": "5", "quote": "we conclude"}]},
            {"note_id": "N4", "type": "discussion_note", "text": "limitations",
             "anchors": [{"section_id": "S4", "page": "4", "quote": "limited by"}]},
        ],
    }


def self_test():
    ok = True
    e, w, cov = check(_valid_sample())
    if e:
        ok = False
        print("FAIL valid sample should pass, got errors:", e)
    else:
        print("PASS valid sample -> 0 errors; coverage_rate=%.3f" % cov["anchor_coverage_rate"])

    d = _valid_sample()
    d["notes"][0]["anchors"] = [{"section_id": "S9", "page": "3"}]  # bad section + no quote
    d["notes"][1]["anchors"] = []  # method note unanchored
    e2, w2, cov2 = check(d)
    if not e2:
        ok = False
        print("FAIL broken sample should error")
    else:
        print("PASS broken sample -> %d errors (bad section_id / method note unanchored)" % len(e2))
    return ok


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="note_anchors.py",
        description="Check anchor coverage and locator format for the structured-notes result.json.",
    )
    p.add_argument("path", nargs="?", help="path to result.json (default: /app/output/result.json then ./result.json)")
    p.add_argument("--json", action="store_true", help="emit machine-readable JSON report")
    p.add_argument("--self-test", action="store_true", help="run self-contained checks and exit")
    args = p.parse_args(argv)

    if args.self_test:
        sys.exit(0 if self_test() else 1)

    path = args.path
    if not path:
        for cand in ("/app/output/result.json", "result.json"):
            if os.path.exists(cand):
                path = cand
                break
    if not path or not os.path.exists(path):
        print("error: result.json not found (pass path explicitly)", file=sys.stderr)
        return 2

    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print("error: cannot read/parse JSON: %s" % exc, file=sys.stderr)
        return 2

    errors, warnings, cov = check(data)
    if args.json:
        print(json.dumps({"valid": not errors, "errors": errors,
                          "warnings": warnings, **cov},
                         ensure_ascii=False, indent=2))
    else:
        if not errors:
            print("OK: anchors resolve and key sections covered (rate=%.3f, %d warnings)" % (cov["anchor_coverage_rate"], len(warnings)))
        else:
            print("FAIL: %d errors, %d warnings" % (len(errors), len(warnings)))
        for e in errors:
            print("  [error]   " + e)
        for w in warnings:
            print("  [warning] " + w)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
