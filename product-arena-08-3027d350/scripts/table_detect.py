#!/usr/bin/env python3
"""table_detect.py — deterministic detection of table-like regions from the
canonical block JSONL (see layout_normalize.py).

Heuristic (stdlib-only; works on text lines + bboxes, not ruling lines):
  1. group lines by page and split them into layout columns (same wide-block
     left-edge clustering as reading_order.py) so that two-column PROSE is not
     mistaken for a two-column TABLE
  2. within each column group, cluster lines into rows by y0 (`--row-tol`)
  3. a row is a candidate table row if it has >= `--min-cells` text cells
  4. consecutive candidate rows form a band (merged single-cell rows are
     allowed to continue a band); bands separated by prose or big gaps split
  5. sub-column centers are clustered from cell left edges (`--col-tol`)
  6. cells are assigned to the sub-column they cover; a cell covering >= 2
     sub-column centers is a merged/spanning cell (colspan)
  7. the nearest preceding "Table N" / "Tab. N" line is attached as caption
  8. bands detected in different layout columns whose vertical ranges overlap
     are merged back into one table (full-width / multi-column table)

Pass `--whole-page` to skip the column split for pages that are essentially one
large table. Output: tables[].{id,page,bbox,columns,rows,caption,merged_cells,
confidence,note}. This is a LAYOUT HYPOTHESIS; verify cell ownership against the
rendered page image before relying on it.

Exit code: 0 = completed, 2 = input error. Use --self-test for a self-check.
"""
import argparse
import json
import math
import re
import sys
from collections import defaultdict

REQUIRED = ("page", "x0", "y0", "x1", "y1", "text")
CAPTION_RE = re.compile(r"^\s*(table|tab\.|supplementary\s+table)\s*\d*",
                        re.IGNORECASE)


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


def overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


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


def split_columns(lines, gap_eps, min_col_width_frac, min_span_overlap):
    """Return (groups_by_column, span_lines) using wide-block clustering."""
    if not lines:
        return {}, []
    x_min = min(b["x0"] for b in lines)
    x_max = max(b["x1"] for b in lines)
    text_width = max(1.0, x_max - x_min)
    wide = [b for b in lines
            if (b["x1"] - b["x0"]) >= min_col_width_frac * text_width]
    if len(wide) < 2:
        wide = lines
    clusters = cluster_values([b["x0"] for b in wide], gap_eps)
    clusters = _merge_small_clusters(clusters, 2)
    clusters.sort(key=lambda cl: min(cl))
    left_edges = [min(cl) for cl in clusters]
    ranges = []
    for c, le in enumerate(left_edges):
        right = left_edges[c + 1] if c + 1 < len(left_edges) else math.inf
        ranges.append([le, right])

    groups = defaultdict(list)
    spans = []
    for b in lines:
        ovs = [overlap(b["x0"], b["x1"], c0, c1) for c0, c1 in ranges]
        best = max(range(len(ovs)), key=lambda i: ovs[i])
        wide_count = sum(1 for o in ovs if o >= min_span_overlap)
        if wide_count >= 2:
            spans.append(b)
        else:
            groups[best].append(b)
    return dict(groups), spans


def build_rows(lines, row_tol):
    lines = sorted(lines, key=lambda b: (b["y0"], b["x0"]))
    rows = []
    for b in lines:
        if rows and b["y0"] - rows[-1]["y0"] <= row_tol:
            rows[-1]["cells"].append(b)
            rows[-1]["y1"] = max(rows[-1]["y1"], b["y1"])
        else:
            rows.append({"y0": b["y0"], "y1": b["y1"], "cells": [b]})
    for r in rows:
        r["cells"].sort(key=lambda b: b["x0"])
    return rows


def cell_columns(cells, col_tol):
    xs = [c["x0"] for c in cells]
    if not xs:
        return []
    clusters = cluster_values(xs, col_tol)
    return [sum(cl) / len(cl) for cl in clusters]


def assign_matrix(rows, centers):
    ncols = len(centers)
    matrix, merged = [], []
    for ri, row in enumerate(rows):
        cells = [""] * ncols
        for c in row["cells"]:
            covered = [i for i, x in enumerate(centers)
                       if c["x0"] - 1e-6 <= x <= c["x1"] + 1e-6]
            if not covered:
                ci = min(range(ncols), key=lambda i: abs(centers[i] - c["x0"]))
            else:
                ci = covered[0]
            if len(covered) >= 2:
                merged.append({"row": ri, "col": ci, "colspan": len(covered),
                               "text": c["text"]})
            cells[ci] = (c["text"] if cells[ci] == ""
                         else cells[ci] + " " + c["text"])
        matrix.append({"y0": row["y0"], "y1": row["y1"], "cells": cells})
    return matrix, merged


def find_caption(all_lines, table_y0, caption_prox):
    above = [b for b in all_lines if b["y1"] <= table_y0
             and (table_y0 - b["y1"]) <= caption_prox
             and b["text"].strip()]
    if not above:
        return None
    best = max(above, key=lambda b: b["y1"])
    if CAPTION_RE.match(best["text"] or ""):
        return {"text": best["text"].strip(), "page": best["page"],
                "bbox": [round(best["x0"], 2), round(best["y0"], 2),
                         round(best["x1"], 2), round(best["y1"], 2)]}
    return None


def detect_in_lines(lines, page, all_lines, args, band_id,
                    require_caption=False):
    """Detect tables within one group of lines.

    When require_caption is True, only bands with a "Table N"/"Tab. N" caption
    are kept (used by the whole-page safety pass, so two-column prose without a
    caption is not misreported as a table).
    """
    rows = build_rows(lines, args.row_tol)
    rows = [r for r in rows if any(c["text"].strip() for c in r["cells"])]
    if not rows:
        return []

    x_min = min(c["x0"] for r in rows for c in r["cells"])
    x_max = max(c["x1"] for r in rows for c in r["cells"])
    text_width = max(1.0, x_max - x_min)

    def cell_count(row):
        return len([c for c in row["cells"] if c["text"].strip()])

    def is_wide_single(row):
        cells = [c for c in row["cells"] if c["text"].strip()]
        return (len(cells) == 1
                and (cells[0]["x1"] - cells[0]["x0"]) >=
                args.wide_single_frac * text_width)

    bands, current = [], None
    for row in rows:
        if current is not None and (row["y0"] - current[-1]["y1"] > args.row_gap):
            if len(current) >= args.min_rows:
                bands.append(current)
            current = None
        is_candidate = cell_count(row) >= args.min_cells
        if is_candidate or (current is not None and is_wide_single(row)):
            if current is None:
                current = [row]
            else:
                current.append(row)
        else:
            if current is not None:
                if len(current) >= args.min_rows:
                    bands.append(current)
                current = None
    if current is not None and len(current) >= args.min_rows:
        bands.append(current)

    tables = []
    for bi, band in enumerate(bands):
        cells = [c for r in band for c in r["cells"] if c["text"].strip()]
        centers = cell_columns(cells, args.col_tol)
        if len(centers) < 2:
            continue
        matrix, merged = assign_matrix(band, centers)
        filled = sum(1 for r in matrix for v in r["cells"] if v.strip())
        confidence = round(filled / len(cells), 3) if cells else 0.0
        x0 = min(c["x0"] for c in cells); x1 = max(c["x1"] for c in cells)
        y0 = band[0]["y0"]; y1 = band[-1]["y1"]
        caption = find_caption(all_lines, y0, args.caption_prox)
        if require_caption and caption is None:
            continue
        note = None
        if args.page_height and y0 <= args.page_height * args.top_band:
            note = "band starts at top of page; possible continued table"
        tables.append({
            "id": "table-p%d-band%d" % (page, band_id + bi),
            "page": page,
            "bbox": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
            "columns": len(centers),
            "column_centers": [round(c, 2) for c in centers],
            "caption": caption,
            "rows": [{"y0": round(r["y0"], 2), "y1": round(r["y1"], 2),
                      "cells": r["cells"]} for r in matrix],
            "merged_cells": merged,
            "confidence": confidence,
            "method": "column-split row/column alignment heuristic",
            "note": note,
        })
    return tables


def v_overlap(a, b):
    return max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def merge_tables(tables, row_tol):
    """Merge bands from different columns that overlap vertically."""
    changed = True
    while changed:
        changed = False
        for i in range(len(tables)):
            for j in range(i + 1, len(tables)):
                a, b = tables[i], tables[j]
                if a["page"] != b["page"]:
                    continue
                a_h = a["bbox"][3] - a["bbox"][1]
                b_h = b["bbox"][3] - b["bbox"][1]
                overlap = v_overlap(a["bbox"], b["bbox"])
                if overlap < 0.6 * min(a_h, b_h):
                    continue
                # combine rows by y0 (left table cells first)
                rows = sorted(a["rows"] + b["rows"], key=lambda r: r["y0"])
                combined = []
                for r in rows:
                    if combined and abs(r["y0"] - combined[-1]["y0"]) <= row_tol:
                        combined[-1]["cells"] = combined[-1]["cells"] + r["cells"]
                        combined[-1]["y1"] = max(combined[-1]["y1"], r["y1"])
                    else:
                        combined.append({"y0": r["y0"], "y1": r["y1"],
                                         "cells": list(r["cells"])})
                for r in combined:
                    r["cells"].sort(key=lambda c: c["x0"])
                merged = {
                    "id": a["id"] + "+" + b["id"],
                    "page": a["page"],
                    "bbox": [min(a["bbox"][0], b["bbox"][0]),
                             min(a["bbox"][1], b["bbox"][1]),
                             max(a["bbox"][2], b["bbox"][2]),
                             max(a["bbox"][3], b["bbox"][3])],
                    "columns": a["columns"] + b["columns"],
                    "column_centers": a["column_centers"] + b["column_centers"],
                    "caption": a["caption"] or b["caption"],
                    "rows": combined,
                    "merged_cells": a["merged_cells"] + b["merged_cells"],
                    "confidence": round(min(a["confidence"], b["confidence"]), 3),
                    "method": "merged across layout columns",
                    "note": (a["note"] or b["note"]),
                }
                tables[i] = merged
                tables.pop(j)
                changed = True
                break
            if changed:
                break
    return tables


def bbox_iou(a, b):
    ax0, ay0, ax1, ay1 = a["bbox"]
    bx0, by0, bx1, by1 = b["bbox"]
    ix = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    iy = max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = ix * iy
    area_a = max(0.0, (ax1 - ax0) * (ay1 - ay0))
    area_b = max(0.0, (bx1 - bx0) * (by1 - by0))
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def dedupe_tables(tables):
    out = []
    for t in tables:
        if any(bbox_iou(t, o) > 0.5 for o in out):
            continue
        out.append(t)
    return out


def detect_tables(blocks, args):
    by_page = {}
    for b in blocks:
        by_page.setdefault(b["page"], []).append(b)

    tables = []
    for page in sorted(by_page):
        lines = by_page[page]
        if args.page_height:
            top_cut = args.page_height * args.top_band
            bottom_cut = args.page_height * (1.0 - args.bottom_band)
            lines = [b for b in lines
                     if top_cut <= b["y0"] and b["y1"] <= bottom_cut]
        if not lines:
            continue
        band_id = 0
        if args.whole_page:
            tables.extend(detect_in_lines(lines, page, lines, args, band_id))
            continue
        groups, spans = split_columns(lines, args.gap_eps,
                                      args.min_col_width_frac,
                                      args.min_span_overlap)
        if spans:
            tables.extend(detect_in_lines(spans, page, lines, args, band_id))
            band_id += 1000
        for col in sorted(groups):
            tables.extend(detect_in_lines(groups[col], page, lines, args,
                                          band_id))
            band_id += 1000
        # whole-page safety pass: catch full-width tables whose cells live in
        # different layout columns (each piece has only one cell per row, so the
        # per-column pass cannot see them). require_caption keeps two-column
        # prose from being misreported as a table.
        tables.extend(detect_in_lines(lines, page, lines, args, band_id,
                                      require_caption=True))
    return merge_tables(dedupe_tables(tables), args.row_tol)


def main(argv):
    ap = argparse.ArgumentParser(
        description="Detect table-like regions in block JSONL.")
    ap.add_argument("blocks_jsonl", nargs="?", default="-",
                    help="input block JSONL, or '-' for stdin (default: -)")
    ap.add_argument("out_json", nargs="?", default="-",
                    help="output JSON path, or '-' for stdout (default: -)")
    ap.add_argument("--row-tol", type=float, default=2.0,
                    help="y tolerance (points) to group lines into a row "
                         "(default: 2.0)")
    ap.add_argument("--col-tol", type=float, default=4.0,
                    help="x tolerance (points) to cluster cell columns "
                         "(default: 4.0)")
    ap.add_argument("--row-gap", type=float, default=8.0,
                    help="max vertical gap (points) between table rows "
                         "(default: 8.0)")
    ap.add_argument("--min-cells", type=int, default=2,
                    help="min text cells for a candidate row (default: 2)")
    ap.add_argument("--min-rows", type=int, default=2,
                    help="min rows for a table band (default: 2)")
    ap.add_argument("--wide-single-frac", type=float, default=0.6,
                    help="min single-cell width as fraction of group text "
                         "width to count as a spanning/merged row "
                         "(default: 0.6)")
    ap.add_argument("--caption-prox", type=float, default=24.0,
                    help="max distance (points) above table to look for a "
                         "caption (default: 24.0)")
    ap.add_argument("--gap-eps", type=float, default=40.0,
                    help="min x0 gap (points) that starts a new column for "
                         "column split (default: 40.0)")
    ap.add_argument("--min-col-width-frac", type=float, default=0.35,
                    help="min block width as fraction of page text width to "
                         "count as column-defining (default: 0.35)")
    ap.add_argument("--min-span-overlap", type=float, default=15.0,
                    help="min overlap into a second column to count as "
                         "spanning (default: 15.0)")
    ap.add_argument("--whole-page", action="store_true",
                    help="skip column split; treat the page as one region "
                         "(for full-page tables)")
    ap.add_argument("--page-height", type=float, default=None,
                    help="page height for header/footer band filtering")
    ap.add_argument("--top-band", type=float, default=0.07,
                    help="top fraction filtered out (default: 0.07)")
    ap.add_argument("--bottom-band", type=float, default=0.07,
                    help="bottom fraction filtered out (default: 0.07)")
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

    tables = detect_tables(blocks, args)
    result = {
        "tables": tables,
        "uncertainty": ("table detection is a column-split row/column alignment "
                        "heuristic; verify merged cells and cell ownership "
                        "against the rendered page image"),
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out_json == "-":
        sys.stdout.write(text + "\n")
    else:
        with open(args.out_json, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


def _args(**kw):
    base = dict(row_tol=2.0, col_tol=4.0, row_gap=8.0, min_cells=2,
                min_rows=2, wide_single_frac=0.6, caption_prox=24.0,
                gap_eps=40.0, min_col_width_frac=0.35, min_span_overlap=15.0,
                whole_page=False, page_height=None, top_band=0.07,
                bottom_band=0.07)
    base.update(kw)
    return argparse.Namespace(**base)


def _self_test():
    # Single-column table with a merged row.
    blocks = [
        {"page": 1, "x0": 72, "y0": 200, "x1": 400, "y1": 214,
         "text": "Table 1. Parameters"},
        {"page": 1, "x0": 72, "y0": 230, "x1": 180, "y1": 244, "text": "Name"},
        {"page": 1, "x0": 200, "y0": 230, "x1": 400, "y1": 244, "text": "Value"},
        {"page": 1, "x0": 72, "y0": 246, "x1": 180, "y1": 260, "text": "alpha"},
        {"page": 1, "x0": 200, "y0": 246, "x1": 400, "y1": 260, "text": "0.5"},
        {"page": 1, "x0": 72, "y0": 262, "x1": 400, "y1": 276,
         "text": "merged row label"},
    ]
    tables = detect_tables(blocks, _args())
    assert len(tables) == 1, tables
    t = tables[0]
    assert t["columns"] == 2 and t["caption"] is not None, t
    assert any(m["colspan"] == 2 for m in t["merged_cells"]), t["merged_cells"]

    # Two-column prose must NOT be detected as a table.
    two_col_prose = [
        {"page": 1, "x0": 72, "y0": 100, "x1": 288, "y1": 114,
         "text": "Left column paragraph one."},
        {"page": 1, "x0": 324, "y0": 100, "x1": 540, "y1": 114,
         "text": "Right column paragraph one."},
        {"page": 1, "x0": 72, "y0": 120, "x1": 288, "y1": 134,
         "text": "Left column paragraph two."},
        {"page": 1, "x0": 324, "y0": 120, "x1": 540, "y1": 134,
         "text": "Right column paragraph two."},
    ]
    assert detect_tables(two_col_prose, _args()) == []

    # A table in the right column of a two-column page is still found.
    two_col = two_col_prose + [
        {"page": 1, "x0": 324, "y0": 160, "x1": 540, "y1": 174,
         "text": "Table 2. Metrics"},
        {"page": 1, "x0": 324, "y0": 180, "x1": 420, "y1": 194,
         "text": "Model"},
        {"page": 1, "x0": 430, "y0": 180, "x1": 540, "y1": 194,
         "text": "Score"},
        {"page": 1, "x0": 324, "y0": 196, "x1": 420, "y1": 210,
         "text": "Ours"},
        {"page": 1, "x0": 430, "y0": 196, "x1": 540, "y1": 210,
         "text": "0.91"},
    ]
    tables2 = detect_tables(two_col, _args())
    assert len(tables2) == 1 and tables2[0]["caption"], tables2
    assert tables2[0]["columns"] == 2, tables2

    # Full-width table whose cells live in different layout columns: the
    # whole-page caption-anchored pass must recover it as ONE table.
    full_width = [
        {"page": 1, "x0": 72, "y0": 60, "x1": 540, "y1": 74,
         "text": "Table 3. Full width"},
        {"page": 1, "x0": 72, "y0": 90, "x1": 200, "y1": 104, "text": "A"},
        {"page": 1, "x0": 240, "y0": 90, "x1": 400, "y1": 104, "text": "B"},
        {"page": 1, "x0": 72, "y0": 106, "x1": 200, "y1": 120, "text": "1"},
        {"page": 1, "x0": 240, "y0": 106, "x1": 400, "y1": 120, "text": "2"},
    ]
    tables3 = detect_tables(full_width, _args())
    assert len(tables3) == 1, tables3
    assert tables3[0]["columns"] == 2 and tables3[0]["caption"], tables3
    assert len(tables3[0]["rows"]) == 2, tables3

    print("self-test PASS: table_detect.py (merged cell + column split + "
          "full-width)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
