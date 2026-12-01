#!/usr/bin/env python3
"""layout_normalize.py — normalize a per-page text/bbox dump into the canonical
block JSONL format consumed by the other scripts in this Skill.

Canonical block (one JSON object per line):

    {"page": 1, "x0": 72.0, "y0": 100.0, "x1": 360.0, "y1": 114.0,
     "text": "1 Introduction", "kind": "text"}

  * `page`    1-based page number (int >= 1)
  * `x0,y0,x1,y1`  PDF points, TOP-LEFT origin, y grows downward
  * `text`    extracted text of the line/block (may be empty for image-only)
  * `kind`    optional: text | header | footer | caption | table_cell | equation

This normalizer does not parse PDF. The Agent must first produce a raw dump with
the platform `pdf-text-tool` (per page, with coordinates), then map that output
into the fields above (origin convention: top-left). If the platform tool reports
bottom-left origin, convert with `y_top = page_height - y_bottom` before feeding
this script.

Normalization performed:
  * enforce int page, float coordinates, numeric ordering x0<x1 / y0<y1
  * strip NUL / control characters from text
  * keep unknown extra fields, drop nothing silently
  * report skipped malformed lines and out-of-page boxes to stderr

Exit code: 0 = normalized (some malformed lines may be skipped with warnings),
2 = input unreadable. Use --self-test for a self-contained check.
"""
import argparse
import json
import sys

REQUIRED = ("page", "x0", "y0", "x1", "y1", "text")


def normalize_block(obj, line_no, width=None, height=None):
    """Return (block, problems) or (None, problems) if the line is unusable."""
    problems = []
    if not isinstance(obj, dict):
        return None, ["line %d: not a JSON object" % line_no]
    missing = [k for k in REQUIRED if k not in obj]
    if missing:
        return None, ["line %d: missing fields %s" % (line_no, ", ".join(missing))]

    try:
        page = int(obj["page"])
        x0 = float(obj["x0"]); y0 = float(obj["y0"])
        x1 = float(obj["x1"]); y1 = float(obj["y1"])
    except (TypeError, ValueError):
        return None, ["line %d: non-numeric page/bbox" % line_no]

    if page < 1:
        return None, ["line %d: page must be >= 1 (got %d)" % (line_no, page)]
    if x1 < x0:
        x0, x1 = x1, x0
        problems.append("line %d: swapped x0/x1" % line_no)
    if y1 < y0:
        y0, y1 = y1, y0
        problems.append("line %d: swapped y0/y1" % line_no)

    text = obj["text"]
    if not isinstance(text, str):
        text = str(text)
    # strip NUL and other C0 control chars except newline/tab are removed anyway
    text = "".join(ch for ch in text if ch >= " " or ch == "\n").replace("\n", " ")

    if width is not None and (x0 < 0 or x1 > width + 1e-6):
        problems.append("line %d: x range %s outside page width %s"
                        % (line_no, (x0, x1), width))
    if height is not None and (y0 < 0 or y1 > height + 1e-6):
        problems.append("line %d: y range %s outside page height %s"
                        % (line_no, (y0, y1), height))

    block = {k: obj[k] for k in obj}  # keep unknown fields
    block.update({"page": page, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                  "text": text})
    return block, problems


def main(argv):
    ap = argparse.ArgumentParser(
        description="Normalize a text/bbox dump into canonical block JSONL.")
    ap.add_argument("blocks_jsonl", nargs="?", default="-",
                    help="input block JSONL, or '-' for stdin (default: -)")
    ap.add_argument("out_jsonl", nargs="?", default="-",
                    help="output normalized JSONL, or '-' for stdout (default: -)")
    ap.add_argument("--page-width", type=float, default=None,
                    help="page width in points for out-of-page warnings")
    ap.add_argument("--page-height", type=float, default=None,
                    help="page height in points for out-of-page warnings")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        if args.blocks_jsonl == "-":
            lines = sys.stdin.read().splitlines()
        else:
            with open(args.blocks_jsonl, "r", encoding="utf-8") as fh:
                lines = fh.read().splitlines()
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    out_lines, skipped = [], 0
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError as exc:
            skipped += 1
            print("WARN: line %d: invalid JSON: %s" % (i, exc), file=sys.stderr)
            continue
        block, problems = normalize_block(
            obj, i, width=args.page_width, height=args.page_height)
        for p in problems:
            print("WARN: %s" % p, file=sys.stderr)
        if block is None:
            skipped += 1
            continue
        out_lines.append(json.dumps(block, ensure_ascii=False))

    if args.out_jsonl == "-":
        sys.stdout.write("\n".join(out_lines))
        if out_lines:
            sys.stdout.write("\n")
    else:
        with open(args.out_jsonl, "w", encoding="utf-8") as fh:
            fh.write("\n".join(out_lines))
            if out_lines:
                fh.write("\n")

    print("normalized %d blocks, skipped %d malformed lines"
          % (len(out_lines), skipped), file=sys.stderr)
    return 0


def _self_test():
    raw = [
        {"page": 1, "x0": 300, "y0": 110, "x1": 100, "y1": 100,
         "text": "swapped\u0000text", "kind": "text"},
        {"page": 1, "x0": 72, "y0": 120, "x1": 360, "y1": 140, "text": "ok"},
        "not an object",
        {"page": 0, "x0": 1, "y0": 2, "x1": 3, "y1": 4, "text": "bad page"},
    ]
    kept, skipped = [], 0
    for i, obj in enumerate(raw, 1):
        block, problems = normalize_block(obj, i, width=612, height=792)
        if block is None:
            skipped += 1
        else:
            kept.append(block)
    assert skipped == 2, skipped
    assert len(kept) == 2, kept
    assert kept[0]["x0"] == 100 and kept[0]["x1"] == 300, kept[0]
    assert kept[0]["y0"] == 100 and kept[0]["y1"] == 110, kept[0]
    assert "\u0000" not in kept[0]["text"], repr(kept[0]["text"])
    print("self-test PASS: layout_normalize.py (swap / NUL / malformed lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
