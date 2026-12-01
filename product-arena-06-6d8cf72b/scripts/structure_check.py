#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Structure-alignment check: verify the note skeleton mirrors the paper itself.

Addresses "对得上" deterministically. Given the paper's plain text and the
final result.json `structure`, it checks that every declared section heading is
actually grounded in the paper (not invented / not a generic template heading)
and that the section order follows the paper's order.

Match rules (normalization: NFKC, lowercase, collapse whitespace, strip leading
numbering like "1." / "1.1" / "3："):
  1. whole-line match (heading appears as its own line)            -> strongest
  2. line-suffix/substring match within one line                   -> strong
  3. substring match anywhere in the whole text (heading >= 4 chars) -> weak

Severity:
  * errors   -> a declared section heading cannot be found anywhere in the
                paper text (structure is drifting from the paper).
  * warnings -> matched only as a weak substring, or section order in result
                does not follow the paper's order.

Output also gives structure_alignment_rate = matched / total sections.

Python 3 standard library only.
Exit codes: 0 = pass, 1 = errors found, 2 = usage/input error.
"""
import argparse
import json
import re
import sys
import unicodedata

LEAD_NUM_RE = re.compile(r"^\s*\d{1,2}(?:[.\u3002]\d{1,2}){0,3}\s*[.\u3002\u3001:：\-–—]?\s*")


def norm_key(s):
    if s is None:
        return ""
    t = unicodedata.normalize("NFKC", str(s))
    t = t.lower()
    t = LEAD_NUM_RE.sub("", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip(" .:：-–—")


def check(text, structure):
    """Return (errors, warnings, info)."""
    errors = []
    warnings = []
    lines = text.split("\n")
    norm_lines = [norm_key(ln) for ln in lines]
    whole_text = " ".join(norm_lines)

    matched = []
    positions = []
    for i, sec in enumerate(structure):
        if not isinstance(sec, dict):
            errors.append("structure[%d] must be an object" % i)
            continue
        heading = sec.get("heading")
        if not heading:
            errors.append("structure[%d] has no heading" % i)
            continue
        key = norm_key(heading)
        if not key:
            errors.append("structure[%d] heading is empty after normalization" % i)
            continue
        found = None  # (line_index, strength)
        # pass 1: whole-line (strongest), pass 2: suffix, pass 3: substring.
        for li, nl in enumerate(norm_lines):
            if nl == key:
                found = (li, "line")
                break
        if found is None:
            for li, nl in enumerate(norm_lines):
                if key and nl.endswith(key):
                    found = (li, "suffix")
                    break
        if found is None:
            for li, nl in enumerate(norm_lines):
                if len(key) >= 3 and key in nl:
                    found = (li, "substring")
                    break
        if found is None and len(key) >= 4 and key in whole_text:
            idx = whole_text.find(key)
            approx_line = whole_text[:idx].count(" ")  # rough
            found = (approx_line, "weak")
        if found is None:
            errors.append("section '%s' (structure[%d]) not found in the paper text; verify the heading is grounded" % (heading, i))
        else:
            li, strength = found
            matched.append(heading)
            positions.append(li)
            if strength == "weak":
                warnings.append("section '%s' matched only as a weak substring; confirm it is a real section heading" % heading)

    # order check
    for k in range(1, len(positions)):
        if positions[k] < positions[k - 1]:
            warnings.append("section order mismatch: '%s' appears before '%s' in the paper but after in result" % (
                matched[k], matched[k - 1]))
            break

    total = len([s for s in structure if isinstance(s, dict) and s.get("heading")])
    rate = (len(matched) / total) if total else 0.0
    return errors, warnings, {
        "structure_alignment_rate": rate,
        "matched_headings": matched,
        "total_sections": total,
    }


def _sample_text():
    return """\
A Synthetic Study of X

Abstract

We study X.

1. Introduction

X is important.

2. Materials and Methods

We collected n=120 records.

3. Results

X raises Y by 3%.

4. Discussion

The result holds under stationarity.

5. Conclusion

X matters for Y.

References

[1] A. Author.
"""


def self_test():
    ok = True
    structure = [
        {"section_id": "S1", "heading": "Introduction", "role": "introduction"},
        {"section_id": "S2", "heading": "Materials and Methods", "role": "method"},
        {"section_id": "S3", "heading": "Results", "role": "results"},
        {"section_id": "S4", "heading": "Discussion", "role": "discussion"},
        {"section_id": "S5", "heading": "Conclusion", "role": "conclusion"},
    ]
    e, w, info = check(_sample_text(), structure)
    if e or info["structure_alignment_rate"] != 1.0:
        ok = False
        print("FAIL grounded structure should pass with rate 1.0, got errors=%s rate=%.3f" % (e, info["structure_alignment_rate"]))
    else:
        print("PASS grounded structure -> rate=1.0, %d warnings" % len(w))

    bad = structure + [{"section_id": "S9", "heading": "Nonexistent Section", "role": "other"}]
    e2, w2, info2 = check(_sample_text(), bad)
    if not e2:
        ok = False
        print("FAIL invented heading should be flagged")
    else:
        print("PASS invented heading flagged -> rate=%.3f (%d errors)" % (info2["structure_alignment_rate"], len(e2)))
    return ok


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="structure_check.py",
        description="Check that result.json structure headings are grounded in the paper text and ordered correctly.",
    )
    p.add_argument("result_json", nargs="?", help="path to result.json")
    p.add_argument("--paper", required=False, metavar="FILE", help="path to the paper plain-text file (required unless --self-test)")
    p.add_argument("--json", action="store_true", help="emit machine-readable JSON report")
    p.add_argument("--self-test", action="store_true", help="run self-contained checks and exit")
    args = p.parse_args(argv)

    if args.self_test:
        sys.exit(0 if self_test() else 1)

    if not args.paper:
        print("error: --paper FILE is required", file=sys.stderr)
        return 2
    if not args.result_json:
        print("error: result_json is required", file=sys.stderr)
        return 2

    try:
        with open(args.paper, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        print("error: cannot read paper text: %s" % exc, file=sys.stderr)
        return 2
    try:
        with open(args.result_json, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print("error: cannot read/parse result.json: %s" % exc, file=sys.stderr)
        return 2

    structure = data.get("structure") if isinstance(data, dict) else None
    if not isinstance(structure, list):
        print("error: result.json has no structure list", file=sys.stderr)
        return 2

    errors, warnings, info = check(text, structure)
    if args.json:
        print(json.dumps({"valid": not errors, "errors": errors, "warnings": warnings, **info}, ensure_ascii=False, indent=2))
    else:
        if not errors:
            print("OK: structure grounded in paper (rate=%.3f, %d warnings)" % (info["structure_alignment_rate"], len(warnings)))
        else:
            print("FAIL: %d errors, %d warnings (rate=%.3f)" % (len(errors), len(warnings), info["structure_alignment_rate"]))
        for e in errors:
            print("  [error]   " + e)
        for w in warnings:
            print("  [warning] " + w)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
