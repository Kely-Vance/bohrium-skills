#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate the canonical structured-notes result.json produced by the literature-note Skill.

Deterministic, Python 3 standard library only. Two severities:

  * errors   -> block finalization (exit code 1)
  * warnings -> advisory; fix if possible, else keep and note in uncertainty

Checks performed:
  1. JSON parses and is a dict.
  2. Top-level contract keys exist: case_id, status, paper_meta, structure,
     notes, comparison_fields, uncertainty, change_records.
  3. paper_meta has a non-empty title, authors/material_files are lists.
  4. `structure` is a non-empty list of sections aligned to the paper's own
     chapter order; section_id unique; role in the allowed enum.
  5. `notes` is a list of fielded entries; note_id unique; type/certainty/status
     in allowed enums; text non-empty; `conditions` is a list of strings;
     every note has >=1 anchor; each anchor is a dict whose `section_id`
     resolves to `structure`, and has at least one locator
     (page / paragraph / figure / table / quote).
  6. Field completeness: required note types research_question, data, method,
     finding, conclusion, limitation must all be present (missing = error).
     Recommended types condition/concept/variable/comparison/gap = warning.
  7. Cross-references: conflicts_with / related_to must point to existing
     note_id values.

Exit codes: 0 = valid (no errors), 1 = validation errors, 2 = usage/input error.
"""
import argparse
import json
import os
import re
import sys
import unicodedata

# ---------------------------------------------------------------- constants
STATUS_VALUES = ("success", "partial", "failed")
NOTE_TYPES = (
    "research_question", "hypothesis", "data", "method", "condition",
    "finding", "conclusion", "limitation", "concept", "variable",
    "comparison", "gap", "other",
)
SECTION_ROLES = (
    "title", "abstract", "introduction", "background", "method",
    "data", "results", "discussion", "conclusion", "limitation",
    "reference", "appendix", "other",
)
CERTAINTY_VALUES = ("reported", "inferred", "unclear", "conflicting", "absent")
NOTE_STATUS_VALUES = ("confirmed", "needs_verification", "unverified")

REQUIRED_TOP_KEYS = (
    "case_id", "status", "paper_meta", "structure", "notes",
    "comparison_fields", "sources", "uncertainty", "change_records",
)
REQUIRED_NOTE_TYPES = (
    "research_question", "data", "method", "finding", "conclusion", "limitation",
)
RECOMMENDED_NOTE_TYPES = ("condition", "concept", "variable", "comparison", "gap")
REQUIRED_COMPARISON_KEYS = (
    "research_question", "data", "method", "population_or_scope",
    "main_finding", "limitation",
)
LOCATOR_KEYS = ("page", "paragraph", "figure", "table", "quote")
PAGE_RE = re.compile(r"^\d+(\s*[-–—]\s*\d+)?$")
QUOTE_MAX = 300


# ---------------------------------------------------------------- helpers
def _norm(s):
    return unicodedata.normalize("NFKC", str(s))


def _is_str(v, allow_empty=False):
    if not isinstance(v, str):
        return False
    return allow_empty or bool(v.strip())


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


# ---------------------------------------------------------------- validate
def validate(data):
    """Return (errors, warnings, info)."""
    errors = []
    warnings = []
    info = {"present_note_types": [], "missing_required_types": [],
            "missing_recommended_types": []}

    if not isinstance(data, dict):
        errors.append("root must be a JSON object")
        return errors, warnings, info

    # -- top-level keys
    for key in REQUIRED_TOP_KEYS:
        if key not in data:
            errors.append("missing top-level key: %s" % key)

    # -- case_id / status
    if "case_id" in data and not _is_str(data.get("case_id")):
        errors.append("case_id must be a non-empty string")
    if "status" in data:
        if data["status"] not in STATUS_VALUES:
            errors.append("status must be one of %s" % (STATUS_VALUES,))

    # -- paper_meta
    pm = data.get("paper_meta")
    if isinstance(pm, dict):
        if not _is_str(pm.get("title")):
            errors.append("paper_meta.title must be a non-empty string")
        for key in ("authors", "material_files"):
            if key in pm and not isinstance(pm.get(key), list):
                errors.append("paper_meta.%s must be a list" % key)
    elif "paper_meta" in data:
        errors.append("paper_meta must be an object")

    # -- structure
    structure = data.get("structure")
    section_ids = []
    if isinstance(structure, list):
        if not structure:
            errors.append("structure must be a non-empty list (align to paper's own sections)")
        for i, sec in enumerate(structure):
            where = "structure[%d]" % i
            if not isinstance(sec, dict):
                errors.append("%s must be an object" % where)
                continue
            sid = sec.get("section_id")
            if not _is_str(sid):
                errors.append("%s.section_id must be a non-empty string" % where)
                continue
            if sid in section_ids:
                errors.append("duplicate section_id: %s" % sid)
            section_ids.append(sid)
            if not _is_str(sec.get("heading")):
                errors.append("%s.heading must be a non-empty string" % where)
            if sec.get("role") not in SECTION_ROLES:
                errors.append("%s.role must be one of %s" % (where, SECTION_ROLES,))
    elif "structure" in data:
        errors.append("structure must be a list")

    section_id_set = set(section_ids)

    # -- notes
    notes = data.get("notes")
    note_ids = []
    present_types = set()
    if isinstance(notes, list):
        if not notes:
            errors.append("notes must be a non-empty list")
        for i, note in enumerate(notes):
            where = "notes[%d]" % i
            if not isinstance(note, dict):
                errors.append("%s must be an object" % where)
                continue
            nid = note.get("note_id")
            if not _is_str(nid):
                errors.append("%s.note_id must be a non-empty string" % where)
                continue
            if nid in note_ids:
                errors.append("duplicate note_id: %s" % nid)
            note_ids.append(nid)

            ntype = note.get("type")
            if ntype not in NOTE_TYPES:
                errors.append("%s.type must be one of %s" % (where, NOTE_TYPES,))
            else:
                present_types.add(ntype)

            if not _is_str(note.get("text")):
                errors.append("%s.text must be a non-empty string" % where)
            if note.get("certainty") not in CERTAINTY_VALUES:
                errors.append("%s.certainty must be one of %s" % (where, CERTAINTY_VALUES,))
            if note.get("status") not in NOTE_STATUS_VALUES:
                errors.append("%s.status must be one of %s" % (where, NOTE_STATUS_VALUES,))
            if not isinstance(note.get("conditions"), list):
                errors.append("%s.conditions must be a list of strings" % where)
            else:
                for c in note["conditions"]:
                    if not _is_str(c):
                        errors.append("%s.conditions contains a non-string item" % where)

            anchors = note.get("anchors")
            if not isinstance(anchors, list) or not anchors:
                errors.append("%s.anchors must be a non-empty list (each key note must point back to the paper)" % where)
            else:
                for j, a in enumerate(anchors):
                    aw = "%s.anchors[%d]" % (where, j)
                    if not isinstance(a, dict):
                        errors.append("%s must be an object" % aw)
                        continue
                    sid = a.get("section_id")
                    if not _is_str(sid):
                        errors.append("%s.section_id must be a non-empty string" % aw)
                    elif sid not in section_id_set:
                        errors.append("%s.section_id '%s' does not resolve to any structure entry" % (aw, sid))
                    if not _has_locator(a):
                        errors.append("%s needs at least one locator (page/paragraph/figure/table/quote)" % aw)
                    page = a.get("page")
                    if page is not None:
                        if isinstance(page, (int, float)):
                            page = str(int(page))
                        if not isinstance(page, str) or not PAGE_RE.match(_norm(page).strip()):
                            errors.append("%s.page must be like '3' or '3-4'" % aw)
                    quote = a.get("quote")
                    if quote is not None and _is_str(quote) and len(quote) > QUOTE_MAX:
                        warnings.append("%s.quote exceeds %d chars; shorten to a verbatim fragment" % (aw, QUOTE_MAX))
                    elif quote is None:
                        warnings.append("%s.quote missing; a short verbatim quote makes the anchor re-findable" % aw)

            # cross references
            for ref_key in ("conflicts_with", "related_to"):
                refs = note.get(ref_key)
                if refs is None:
                    continue
                if not isinstance(refs, list):
                    errors.append("%s.%s must be a list of note_id strings" % (where, ref_key))
                    continue
                for r in refs:
                    if not _is_str(r):
                        errors.append("%s.%s contains a non-string item" % (where, ref_key))
                    elif r not in note_ids and r not in [n.get("note_id") for n in notes if isinstance(n, dict)]:
                        errors.append("%s.%s references unknown note_id '%s'" % (where, ref_key, r))

            # condition retention discipline
            if ntype in ("finding", "conclusion") and isinstance(note.get("conditions"), list) and not note["conditions"]:
                warnings.append("%s is a %s with empty conditions; explicitly record the prerequisites or mark absence" % (where, ntype))
    elif "notes" in data:
        errors.append("notes must be a list")

    # -- comparison_fields
    cf = data.get("comparison_fields")
    if isinstance(cf, dict):
        for key in REQUIRED_COMPARISON_KEYS:
            if key not in cf:
                errors.append("comparison_fields missing required key: %s" % key)
    elif "comparison_fields" in data:
        errors.append("comparison_fields must be an object")

    # -- sources (evidence locator list)
    src = data.get("sources")
    if isinstance(src, list):
        for s in src:
            if not isinstance(s, (str, dict)):
                errors.append("sources must contain strings or objects")
    elif "sources" in data:
        errors.append("sources must be a list")

    # -- uncertainty / change_records
    unc = data.get("uncertainty")
    if isinstance(unc, list):
        for u in unc:
            if not _is_str(u):
                errors.append("uncertainty must contain only strings")
    elif "uncertainty" in data:
        errors.append("uncertainty must be a list of strings")

    cr = data.get("change_records")
    if isinstance(cr, list):
        for c in cr:
            if not isinstance(c, dict):
                errors.append("change_records items must be objects")
                continue
            if not _is_str(c.get("step")) or not _is_str(c.get("basis")):
                errors.append("each change_record needs non-empty step and basis")
    elif "change_records" in data:
        errors.append("change_records must be a list")

    # -- field completeness
    missing_required = [t for t in REQUIRED_NOTE_TYPES if t not in present_types]
    missing_recommended = [t for t in RECOMMENDED_NOTE_TYPES if t not in present_types]
    if missing_required:
        errors.append("missing required note types: %s (record them, or a note with certainty='absent' stating the paper does not report it)" % ", ".join(missing_required))
    if missing_recommended:
        warnings.append("recommended note types not present: %s" % ", ".join(missing_recommended))
    if "condition" not in present_types and not any(
            isinstance(n, dict) and isinstance(n.get("conditions"), list) and n["conditions"]
            for n in (notes if isinstance(notes, list) else [])):
        warnings.append("no condition-type note and no note carries non-empty conditions; prerequisites for conclusions may be under-recorded")

    # -- honest status
    if isinstance(data, dict) and data.get("status") in ("partial", "failed") and isinstance(unc, list) and not unc:
        warnings.append("status=%s but uncertainty is empty; record what is missing/uncertain" % data.get("status"))

    info["present_note_types"] = sorted(present_types)
    info["missing_required_types"] = missing_required
    info["missing_recommended_types"] = missing_recommended
    return errors, warnings, info


# ---------------------------------------------------------------- self-test
def _valid_sample():
    return {
        "case_id": "demo-06",
        "status": "success",
        "paper_meta": {
            "title": "Synthetic study of X",
            "authors": ["A. Author", "B. Author"],
            "material_files": ["paper.pdf"],
        },
        "structure": [
            {"section_id": "S1", "heading": "Introduction", "role": "introduction"},
            {"section_id": "S2", "heading": "Methods", "role": "method"},
            {"section_id": "S3", "heading": "Results", "role": "results"},
            {"section_id": "S4", "heading": "Discussion", "role": "discussion"},
            {"section_id": "S5", "heading": "Conclusion", "role": "conclusion"},
        ],
        "notes": [
            {"note_id": "N001", "type": "research_question", "text": "What is the effect of X?",
             "anchors": [{"section_id": "S1", "page": "1", "quote": "we ask whether X ..."}],
             "conditions": [], "certainty": "reported", "status": "confirmed",
             "conflicts_with": [], "related_to": []},
            {"note_id": "N002", "type": "data", "text": "n=120 synthetic records.",
             "anchors": [{"section_id": "S2", "page": "2", "quote": "n=120"}],
             "conditions": [], "certainty": "reported", "status": "confirmed",
             "conflicts_with": [], "related_to": []},
            {"note_id": "N003", "type": "method", "text": "Linear regression with controls.",
             "anchors": [{"section_id": "S2", "page": "2", "quote": "linear regression"}],
             "conditions": ["assumes linearity"], "certainty": "reported", "status": "confirmed",
             "conflicts_with": [], "related_to": []},
            {"note_id": "N004", "type": "condition", "text": "Result holds only when X is stationary.",
             "anchors": [{"section_id": "S4", "page": "4", "quote": "assuming stationarity"}],
             "conditions": [], "certainty": "reported", "status": "confirmed",
             "conflicts_with": [], "related_to": ["N005"]},
            {"note_id": "N005", "type": "finding", "text": "X raises Y by 3%.",
             "anchors": [{"section_id": "S3", "page": "3", "table": "Table 1", "quote": "3%"}],
             "conditions": ["N004"], "certainty": "reported", "status": "confirmed",
             "conflicts_with": [], "related_to": []},
            {"note_id": "N006", "type": "conclusion", "text": "X matters for Y under stationarity.",
             "anchors": [{"section_id": "S5", "page": "5", "quote": "we conclude"}],
             "conditions": ["N004"], "certainty": "reported", "status": "confirmed",
             "conflicts_with": [], "related_to": []},
            {"note_id": "N007", "type": "limitation", "text": "Single dataset, no external validation.",
             "anchors": [{"section_id": "S4", "page": "4", "quote": "our study is limited"}],
             "conditions": [], "certainty": "reported", "status": "confirmed",
             "conflicts_with": [], "related_to": []},
        ],
        "comparison_fields": {
            "research_question": "Effect of X", "data": "n=120",
            "method": "regression", "population_or_scope": "synthetic",
            "main_finding": "X raises Y", "limitation": "single dataset",
        },
        "sources": [{"what": "n=120", "page": "2", "section_id": "S2"}],
        "uncertainty": [],
        "change_records": [{"step": "structure", "basis": "paper sections"}],
    }


def _invalid_sample():
    d = _valid_sample()
    d["notes"][0]["note_id"] = "N002"  # duplicate id
    d["notes"][3]["anchors"] = []       # no anchor
    d["notes"].pop()                    # drop limitation -> missing required type
    d["comparison_fields"] = {}
    return d


def self_test():
    ok = True
    e, w, info = validate(_valid_sample())
    if e:
        ok = False
        print("FAIL valid-sample errors:", e)
    else:
        print("PASS valid sample -> 0 errors, %d warnings" % len(w))
    e2, w2, info2 = validate(_invalid_sample())
    if not e2:
        ok = False
        print("FAIL invalid-sample should have errors")
    else:
        print("PASS invalid sample -> %d errors (expected: duplicate id / empty anchors / missing type / bad comparison_fields)" % len(e2))
    if "limitation" not in info2["missing_required_types"]:
        ok = False
        print("FAIL invalid sample should report missing 'limitation'")
    return ok


# ---------------------------------------------------------------- main
def main(argv=None):
    p = argparse.ArgumentParser(
        prog="note_validator.py",
        description="Validate the canonical structured-notes result.json (schema + field completeness).",
    )
    p.add_argument("path", nargs="?", help="path to result.json (default: /app/output/result.json then ./result.json)")
    p.add_argument("--json", action="store_true", help="emit machine-readable JSON report")
    p.add_argument("--self-test", action="store_true", help="run self-contained checks and exit")
    args = p.parse_args(argv)

    if args.self_test:
        ok = self_test()
        sys.exit(0 if ok else 1)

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

    errors, warnings, info = validate(data)
    report = {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "field_coverage": {
            "present_note_types": info["present_note_types"],
            "missing_required_types": info["missing_required_types"],
            "missing_recommended_types": info["missing_recommended_types"],
            "field_completeness_rate": 1.0 - len(info["missing_required_types"]) / len(REQUIRED_NOTE_TYPES),
        },
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if not errors:
            print("OK: schema valid, no errors (%d warnings)" % len(warnings))
        else:
            print("FAIL: %d errors, %d warnings" % (len(errors), len(warnings)))
        for e in errors:
            print("  [error]   " + e)
        for w in warnings:
            print("  [warning] " + w)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
