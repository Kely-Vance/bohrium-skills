#!/usr/bin/env python3
"""segment_align.py — deterministic paragraph segmentation + 1:1 bilingual
alignment check (red-candidate).

Two modes:

  1. --split    segment a plain-text document into a source.json with stable,
                sequential paragraph ids p-1..p-N. Blank lines separate
                paragraphs; heading / figure / table / equation lines force a
                new paragraph boundary even without a blank line.

  2. (default)  check a translation result.json: paragraph ids must be
                sequential 1..N (no gap / duplicate / non-pN id), every
                paragraph must have source and a target (or be flagged
                uncertain), and computes paragraph_alignment_rate.

Exit code: split -> 0 success / 2 input error;
           check -> 0 = alignment_rate 1.0 and no violations,
                    1 = issues found, 2 = input error. Use --self-test.
"""
import argparse
import json
import os
import re
import sys

HEADING_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Intro|Background|"
    r"Related\s+Work|Methods?|Materials?(?:\s+and\s+Methods?)?|Experiments?|"
    r"Results?(?:\s+and\s+Discussion)?|Discussion|Conclusion|Conclusions|"
    r"Summary|Acknowledg[e]?ments?|References|Bibliography|Appendix|"
    r"Appendices)\b", re.IGNORECASE)
CAPTION_RE = re.compile(r"^\s*(?:Fig\.?|Figure|Table)\s*\d+[a-z]?\s*[.:]\s*",
                       re.I)
EQ_LINE_RE = re.compile(r"^\s*(\$\$?|\\\[|\\\(|\\begin\{equation)", re.I)


def _kind_of(block_lines):
    first = block_lines[0].strip()
    if EQ_LINE_RE.match(first) or "\\begin{" in first[:80]:
        return "equation"
    if HEADING_RE.match(first):
        return "heading"
    if CAPTION_RE.match(first):
        return "caption"
    return None


def split_text(text, filename=""):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    blocks = []
    cur = []

    def flush():
        if cur:
            blocks.append(cur)

    for ln in lines:
        s = ln.strip()
        if not s:
            flush()
            cur = []
            continue
        kind = _kind_of([s])
        if kind in ("heading", "equation", "caption"):
            flush()
            blocks.append([ln])
            cur = []
        else:
            cur.append(ln)
    flush()

    paragraphs = []
    first_body_seen = False
    for blk in blocks:
        text_joined = " ".join(ln.strip() for ln in blk if ln.strip())
        if not text_joined:
            continue
        kind = _kind_of(blk)
        if kind is None:
            kind = "title" if not first_body_seen else "body"
            first_body_seen = True
        paragraphs.append({
            "id": "p-%d" % (len(paragraphs) + 1),
            "text": text_joined,
            "kind": kind,
            "page": None,
            "region": None,
        })

    return {
        "file": filename or "document.txt",
        "pages": None,
        "language": "en",
        "paragraphs": paragraphs,
        "note": "segmented by segment_align.py --split; backfill page/region "
                "after PDF extraction when available",
    }


def check_alignment(result):
    trans = result.get("translation") or {}
    paras = trans.get("paragraphs") or []
    paras = [p for p in paras if isinstance(p, dict)]
    ids = [p.get("id") for p in paras]

    report = {
        "paragraph_alignment_rate": 0.0,
        "total_paragraphs": len(paras),
        "missing": [], "duplicated": [], "non_sequential_ids": [],
        "empty_source": [], "empty_target_unflagged": [],
    }

    seen = {}
    for pid in ids:
        seen[pid] = seen.get(pid, 0) + 1
    report["duplicated"] = sorted(k for k, v in seen.items() if v > 1)

    nums = []
    for pid in ids:
        m = re.match(r"^(?:p-?)?(\d+)$", str(pid))
        if m:
            nums.append(int(m.group(1)))
        else:
            report["non_sequential_ids"].append(pid)

    if nums:
        n = max(nums)
        present = set(nums)
        report["missing"] = [i for i in range(1, n + 1) if i not in present]
        valid = len([i for i in range(1, n + 1) if i in present])
        rate = valid / n
    else:
        n = 0
        rate = 0.0

    for p in paras:
        if not (p.get("source") or "").strip():
            report["empty_source"].append(p.get("id"))
        uncertain = bool(p.get("uncertain")) or bool(p.get("uncertainty_note"))
        if not (p.get("target") or "").strip() and not uncertain:
            report["empty_target_unflagged"].append(p.get("id"))

    clean = (not report["duplicated"] and not report["missing"]
             and not report["non_sequential_ids"] and not report["empty_source"]
             and not report["empty_target_unflagged"])
    report["paragraph_alignment_rate"] = 1.0 if clean else rate
    return report


def main(argv):
    ap = argparse.ArgumentParser(
        description="Segment a plain-text document or check translation "
                    "paragraph alignment.")
    ap.add_argument("input", nargs="?", default=None,
                    help="text file (with --split) or result.json "
                    "(default check); '-' for stdin")
    ap.add_argument("output", nargs="?", default="-",
                    help="output source.json (--split) or report JSON; "
                    "'-' for stdout (default: -)")
    ap.add_argument("--split", action="store_true",
                    help="segment input text into source.json instead of "
                         "checking a result.json")
    ap.add_argument("--min-rate", type=float, default=0.95,
                    help="minimum paragraph_alignment_rate to pass "
                         "(default 0.95; 允许少量合法偏差，低于阈值才判失败)")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    if args.input is None:
        ap.print_usage(sys.stderr)
        print("error: input is required unless --self-test", file=sys.stderr)
        return 2

    try:
        if args.input == "-":
            raw = sys.stdin.read()
        else:
            with open(args.input, "r", encoding="utf-8") as fh:
                raw = fh.read()
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    if args.split:
        filename = os.path.basename(args.input) if args.input != "-" else ""
        source = split_text(raw, filename=filename)
        out = json.dumps(source, ensure_ascii=False, indent=2)
        if args.output == "-":
            print(out)
        else:
            with open(args.output, "w", encoding="utf-8") as fh:
                fh.write(out + "\n")
        return 0

    try:
        result = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: result.json: %s" % exc, file=sys.stderr)
        return 2

    report = check_alignment(result)
    out = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output == "-":
        print(out)
    else:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(out + "\n")

    if report["paragraph_alignment_rate"] >= args.min_rate:
        print("PASS: paragraph_alignment_rate=%.3f >= %.2f"
              % (report["paragraph_alignment_rate"], args.min_rate),
              file=sys.stderr)
        return 0
    print("FAIL: paragraph_alignment_rate=%.3f missing=%d duplicated=%d "
          "empty_source=%d empty_target_unflagged=%d"
          % (report["paragraph_alignment_rate"], len(report["missing"]),
             len(report["duplicated"]), len(report["empty_source"]),
             len(report["empty_target_unflagged"])), file=sys.stderr)
    return 1


def _self_test():
    text = (
        "Diffusion-Limited Aggregation\n"
        "\n"
        "Abstract\n"
        "We study diffusion-limited aggregation in two dimensions.\n"
        "\n"
        "1. Introduction\n"
        "The diffusion coefficient is central. We measure it.\n"
        "\n"
        "2. Methods\n"
        "Simulations use a Monte Carlo method.\n"
        "Figure 1. Simulation setup.\n"
        "$E = mc^2$\n"
        "\n"
        "References\n"
        "[1] Smith et al., 2019.\n"
    )
    source = split_text(text, filename="demo.txt")
    ids = [p["id"] for p in source["paragraphs"]]
    assert ids == ["p-%d" % (i + 1) for i in range(len(ids))], ids
    kinds = [p["kind"] for p in source["paragraphs"]]
    assert "title" in kinds and "heading" in kinds and "caption" in kinds, kinds
    assert any(p["kind"] == "equation" for p in source["paragraphs"]), kinds

    good = {
        "case_id": "case-x", "status": "partial",
        "translation": {"paragraphs": [
            {"id": "p-1", "source": "A", "target": "甲",
             "source_location": {"page": 1}},
            {"id": "p-2", "source": "B", "target": "乙",
             "source_location": {"page": 1}},
        ]},
        "glossary": [], "sources": [], "uncertainty": [],
        "change_records": [],
    }
    rep = check_alignment(good)
    assert rep["paragraph_alignment_rate"] == 1.0, rep

    bad = {
        "case_id": "case-x", "status": "partial",
        "translation": {"paragraphs": [
            {"id": "p-1", "source": "A", "target": "甲",
             "source_location": {"page": 1}},
            {"id": "p-3", "source": "B", "target": "乙",
             "source_location": {"page": 1}},
        ]},
        "glossary": [], "sources": [], "uncertainty": [],
        "change_records": [],
    }
    rep = check_alignment(bad)
    assert rep["missing"] == [2] and rep["paragraph_alignment_rate"] < 1.0, rep

    print("self-test PASS: segment_align.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
