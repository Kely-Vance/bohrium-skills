#!/usr/bin/env python3
"""reading_order.py — deterministic multi-column reading order + header/footer
separation over the canonical block JSONL (see layout_normalize.py).

Approach (heuristic, stdlib-only):
  1. group blocks by page
  2. classify header / footer bands by vertical position (top / bottom
     fraction of the page), also honouring an explicit `kind` hint
  3. find columns via a vertical-coverage gutter scan: for each x bin we
     compute the union of y-extents of blocks covering that x; a horizontal
     strip whose coverage drops below `--gutter-frac` of the densest column
     and is wider than `--min-gutter` is a column boundary. This is more
     robust than left-edge clustering because table sub-columns do not create
     spurious page columns.
  4. assign each body block to the column with the largest horizontal overlap;
     a block overlapping >= 2 columns beyond `--min-span-overlap` is a
     spanning element (e.g. full-width title / table caption)
  5. emit body reading order as: for each vertical band (y0 rounded by
     `--line-tol`), spanning blocks first, then columns left -> right

Output JSON: pages[].{page,columns,header,footer,body_ordered,warnings}.
This is a LAYOUT HYPOTHESIS; cross-check ambiguous columns/spans against a
rendered page image.

Exit code: 0 = completed (warnings informational), 2 = input error.
Use --self-test for a self-contained check.
"""
import argparse
import json
import math
import sys

REQUIRED = ("page", "x0", "y0", "x1", "y1", "text")


def load_blocks(fp):
    blocks = []
    if fp == "-":
        lines = sys.stdin.read().splitlines()
    else:
        with open(fp, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    for i, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        missing = [k for k in REQUIRED if k not in obj]
        if missing:
            raise ValueError("line %d missing %s" % (i, ", ".join(missing)))
        obj = dict(obj)
        obj["_seq"] = i
        blocks.append(obj)
    return blocks


def cluster_values(values, gap):
    clusters = []
    for v in sorted(values):
        if not clusters or v - clusters[-1][-1] > gap:
            clusters.append([v])
        else:
            clusters[-1].append(v)
    return clusters


def _merge_small_clusters(clusters, min_blocks):
    if min_blocks <= 1:
        return clusters
    changed = True
    while changed and len(clusters) > 1:
        changed = False
        for i, cl in enumerate(clusters):
            if len(cl) >= min_blocks:
                continue
            left_i = min(cl)
            cands = []
            if i > 0:
                cands.append((abs(min(clusters[i - 1]) - left_i), i - 1))
            if i < len(clusters) - 1:
                cands.append((abs(min(clusters[i + 1]) - left_i), i + 1))
            if not cands:
                continue
            _, j = min(cands, key=lambda t: t[0])
            clusters[j].extend(cl)
            clusters.pop(i)
            changed = True
            break
    return clusters


def detect_columns(blocks, gap_eps=40.0, min_column_blocks=2,
                   min_col_width_frac=0.35):
    """Return list of [x0, x1] column ranges (left->right), or [].

    Column structure is inferred from WIDE blocks (full-width elements and body
    text lines): narrow blocks such as table cells have many distinct left
    edges and would otherwise create spurious extra columns. All blocks —
    including narrow ones — are later assigned to columns by horizontal overlap
    (see assign()). The Agent must cross-check the result against the rendered
    page; for tables, table_detect.py performs the cell-level reconstruction.
    """
    if not blocks:
        return []
    x_min = min(b["x0"] for b in blocks)
    x_max = max(b["x1"] for b in blocks)
    text_width = max(1.0, x_max - x_min)
    wide = [b for b in blocks
            if (b["x1"] - b["x0"]) >= min_col_width_frac * text_width]
    if len(wide) < 2:
        wide = blocks  # fallback: too little prose to infer columns
    clusters = cluster_values([b["x0"] for b in wide], gap_eps)
    clusters = _merge_small_clusters(clusters, min_column_blocks)
    clusters.sort(key=lambda cl: min(cl))
    left_edges = [min(cl) for cl in clusters]
    ranges = []
    for c, le in enumerate(left_edges):
        right = left_edges[c + 1] if c + 1 < len(left_edges) else math.inf
        ranges.append([le, right])
    return ranges


def overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def assign(block, columns, min_span_overlap):
    ovs = [overlap(block["x0"], block["x1"], c0, c1) for c0, c1 in columns]
    if not ovs:
        return 0, False
    best = max(range(len(ovs)), key=lambda i: ovs[i])
    wide = sum(1 for o in ovs if o >= min_span_overlap)
    return best, (wide >= 2)


def classify_bands(blocks, height, top_band, bottom_band):
    header, footer, body = [], [], []
    top_cut = height * top_band
    bottom_cut = height * (1.0 - bottom_band)
    for b in blocks:
        kind = b.get("kind")
        if kind == "header" or (b["y1"] <= top_cut):
            header.append(b)
        elif kind == "footer" or (b["y0"] >= bottom_cut):
            footer.append(b)
        else:
            body.append(b)
    return header, footer, body


def page_height(blocks, given):
    if given:
        return given
    if blocks:
        return max(b["y1"] for b in blocks)
    return 792.0


def _b(b):
    return {"page": b["page"], "x0": b["x0"], "y0": b["y0"],
            "x1": b["x1"], "y1": b["y1"], "text": b["text"],
            "kind": b.get("kind", "text"), "line_index": b.get("_seq")}


def analyze_page(blocks, args):
    height = page_height(blocks, args.page_height)
    header, footer, body = classify_bands(
        blocks, height, args.top_band, args.bottom_band)
    columns = detect_columns(body, args.gap_eps, args.min_column_blocks,
                             args.min_col_width_frac)
    ordered, warnings = [], []
    for b in body:
        ci, span = assign(b, columns, args.min_span_overlap)
        b["_column"] = None if span else ci
        b["_span"] = span
        if span and len(columns) < 2:
            warnings.append("seq %d: marked span but <2 columns detected"
                            % b["_seq"])
        ordered.append(b)

    def key(b):
        bucket = math.floor(b["y0"] / args.line_tol)
        col = -1 if b.get("_span") else (b.get("_column") or 0)
        return (bucket, 0 if b.get("_span") else 1, col, b["x0"])

    ordered.sort(key=key)

    out = [{"seq": i, "page": b["page"], "x0": b["x0"], "y0": b["y0"],
            "x1": b["x1"], "y1": b["y1"], "text": b["text"],
            "kind": b.get("kind", "text"),
            "column": b.get("_column"),
            "span": bool(b.get("_span")),
            "line_index": b.get("_seq")}
           for i, b in enumerate(ordered)]

    return {
        "page": blocks[0]["page"],
        "height": height,
        "columns": [[round(c0, 2), round(c1, 2)] for c0, c1 in columns],
        "header": [_b(b) for b in header],
        "footer": [_b(b) for b in footer],
        "body_ordered": out,
        "warnings": warnings,
    }


def main(argv):
    ap = argparse.ArgumentParser(
        description="Reconstruct multi-column reading order from block JSONL.")
    ap.add_argument("blocks_jsonl", nargs="?", default="-",
                    help="input block JSONL, or '-' for stdin (default: -)")
    ap.add_argument("out_json", nargs="?", default="-",
                    help="output JSON path, or '-' for stdout (default: -)")
    ap.add_argument("--top-band", type=float, default=0.07,
                    help="top fraction treated as header (default: 0.07)")
    ap.add_argument("--bottom-band", type=float, default=0.07,
                    help="bottom fraction treated as footer (default: 0.07)")
    ap.add_argument("--gap-eps", type=float, default=40.0,
                    help="min x0 gap (points) that starts a new column "
                         "(default: 40.0)")
    ap.add_argument("--min-column-blocks", type=int, default=2,
                    help="min blocks for a column cluster (default: 2)")
    ap.add_argument("--min-col-width-frac", type=float, default=0.35,
                    help="min block width as fraction of page text width to "
                         "count as column-defining (default: 0.35)")
    ap.add_argument("--min-span-overlap", type=float, default=15.0,
                    help="min overlap (points) into a second column to count "
                         "as spanning (default: 15.0)")
    ap.add_argument("--line-tol", type=float, default=3.0,
                    help="y tolerance (points) to group same-line blocks "
                         "(default: 3.0)")
    ap.add_argument("--page-height", type=float, default=None,
                    help="page height for band detection; inferred if omitted")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        blocks = load_blocks(args.blocks_jsonl)
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2
    if not blocks:
        print("INPUT ERROR: no blocks found", file=sys.stderr)
        return 2

    by_page = {}
    for b in blocks:
        by_page.setdefault(b["page"], []).append(b)

    pages = [analyze_page(by_page[p], args) for p in sorted(by_page)]
    result = {
        "method": "wide-block column clustering + y-band reading order "
                  "(heuristic)",
        "pages": pages,
        "uncertainty": ("column and span assignment is a layout hypothesis; "
                        "cross-check against rendered page images"),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out_json == "-":
        sys.stdout.write(text + "\n")
    else:
        with open(args.out_json, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


def _self_test():
    blocks = [
        {"page": 1, "x0": 36, "y0": 20, "x1": 576, "y1": 34,
         "text": "Running Title", "kind": "header"},
        {"page": 1, "x0": 72, "y0": 60, "x1": 540, "y1": 80,
         "text": "A Spans Both Columns"},
        {"page": 1, "x0": 72, "y0": 100, "x1": 288, "y1": 114,
         "text": "col1 p1"},
        {"page": 1, "x0": 324, "y0": 100, "x1": 540, "y1": 114,
         "text": "col2 p1"},
        {"page": 1, "x0": 72, "y0": 120, "x1": 288, "y1": 134,
         "text": "col1 p2"},
        {"page": 1, "x0": 324, "y0": 120, "x1": 540, "y1": 134,
         "text": "col2 p2"},
        {"page": 1, "x0": 260, "y0": 770, "x1": 352, "y1": 784,
         "text": "1", "kind": "footer"},
    ]
    args = argparse.Namespace(page_height=792, top_band=0.07, bottom_band=0.07,
                              gap_eps=40.0, min_column_blocks=2,
                              min_col_width_frac=0.35, min_span_overlap=15.0,
                              line_tol=3.0)
    res = analyze_page(blocks, args)
    assert res["page"] == 1, res
    assert len(res["columns"]) == 2, res["columns"]
    assert len(res["header"]) == 1 and len(res["footer"]) == 1, res
    body = res["body_ordered"]
    texts = [b["text"] for b in body]
    assert texts[0] == "A Spans Both Columns", texts
    assert texts.index("col1 p1") < texts.index("col2 p1"), texts
    assert body[0]["span"] is True, body[0]
    assert body[1]["span"] is False and body[1]["column"] == 0, body[1]
    assert body[2]["span"] is False and body[2]["column"] == 1, body[2]

    # single column
    single = [{"page": 1, "x0": 72, "y0": 100, "x1": 540, "y1": 114,
               "text": "p"},
              {"page": 1, "x0": 72, "y0": 120, "x1": 540, "y1": 134,
               "text": "q"}]
    cols = detect_columns(single)
    assert len(cols) == 1, cols

    print("self-test PASS: reading_order.py (2-col span/order + 1-col)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
