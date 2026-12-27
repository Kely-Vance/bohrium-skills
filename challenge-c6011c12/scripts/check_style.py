#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_style.py — 系列图风格一致性校验（F1 G01 素材与风格统一）

对生成的 SVG 系列图逐图提取配色、字体、元素类型与数量，与原始图及给定规则比对，
输出风格一致性报告（common 调色板/字体、节点数是否被改动、各图差异）。

用法：
  check_style.py <config.json> <outdir>
config.json:
{
  "figures": [
    {"path": "fig1.svg", "original": "fig1_orig.svg", "id": "fig1"},   # original 可选
    ...
  ],
  "expected_palette": ["#1f77b4"],   # 可选：要求统一的配色
  "expected_fonts": ["Arial"]        # 可选：要求统一的字体
}
产出 outdir/style_report.json
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

TAGS = ["path", "circle", "rect", "line", "polyline", "polygon", "text", "ellipse", "g", "image"]
COLOR_RE = re.compile(r"^#?[0-9a-fA-F]{3,8}$")


def _color_value(s):
    s = (s or "").strip()
    if COLOR_RE.match(s):
        s = s.lstrip("#")
        if len(s) == 3 or len(s) == 4:
            s = "".join(c * 2 for c in s)
        if len(s) == 6:
            return "#" + s.lower()
    return None


def _parse_svg(path):
    out = {"path": path, "colors": set(), "fonts": set(), "font_sizes": set(), "counts": {},
           "exists": False, "kind": None}
    if not path or not os.path.exists(path):
        return out
    out["exists"] = True
    ext = os.path.splitext(path)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"):
        out["kind"] = "raster"
        out["needs_visual_check"] = True
        return out
    out["kind"] = "vector"
    try:
        tree = ET.parse(path)
    except Exception as e:
        out["parse_error"] = str(e)
        out["needs_visual_check"] = True
        return out
    root = tree.getroot()
    ns = ""
    if "}" in root.tag:
        ns = root.tag.split("}")[0] + "}"
    for el in root.iter():
        tag = el.tag.replace(ns, "")
        if tag in TAGS:
            out["counts"][tag] = out["counts"].get(tag, 0) + 1
        for attr in ("fill", "stroke"):
            v = _color_value(el.get(attr))
            if v and v not in ("#none",):
                out["colors"].add(v)
        if el.get("font-family"):
            out["fonts"].add(str(el.get("font-family")).strip())
        if el.get("font-size"):
            out["font_sizes"].add(str(el.get("font-size")).strip())
        style = el.get("style") or ""
        for part in style.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                k, v = k.strip(), v.strip()
                if k in ("fill", "stroke"):
                    c = _color_value(v)
                    if c:
                        out["colors"].add(c)
                if k == "font-family":
                    out["fonts"].add(v)
                if k == "font-size":
                    out["font_sizes"].add(v)
    return out


def _compare_counts(new, orig):
    if not orig or not orig.get("exists"):
        return None
    diffs = {}
    for tag in set(list(new.get("counts", {}).keys()) + list(orig.get("counts", {}).keys())):
        a = new.get("counts", {}).get(tag, 0)
        b = orig.get("counts", {}).get(tag, 0)
        if a != b:
            diffs[tag] = {"original": b, "new": a}
    return diffs


def main():
    if len(sys.argv) < 3:
        print("用法: check_style.py <config.json> <outdir>", file=sys.stderr)
        return 2
    cfg_path, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)

    figures = cfg.get("figures", [])
    if not isinstance(figures, list):
        figures = []
        parse_note = "figures 不是列表，已按空列表处理"
    else:
        parse_note = None
    parsed = []
    for fig in figures:
        p = _parse_svg(fig.get("path"))
        p["id"] = fig.get("id") or os.path.basename(fig.get("path", ""))
        p["original"] = _parse_svg(fig.get("original")) if fig.get("original") else None
        p["node_count_diff"] = _compare_counts(p, p["original"])
        p["colors"] = sorted(p["colors"])
        p["fonts"] = sorted(p["fonts"])
        p["font_sizes"] = sorted(p["font_sizes"])
        p["counts"] = p["counts"]
        parsed.append(p)

    # 一致性：所有图共有的颜色/字体
    existing = [p for p in parsed if p.get("exists")]
    common_colors = set.intersection(*[set(p["colors"]) for p in existing]) if existing else set()
    common_fonts = set.intersection(*[set(p["fonts"]) for p in existing]) if existing else set()

    report = {
        "figures": parsed,
        "consistency": {
            "common_colors": sorted(common_colors),
            "common_fonts": sorted(common_fonts),
            "n_figures": len(existing),
        },
    }
    if parse_note:
        report["parse_note"] = parse_note
    if cfg.get("expected_palette"):
        exp = set(_color_value(c) or c for c in cfg["expected_palette"])
        report["consistency"]["palette_match"] = sorted(exp & common_colors)
        report["consistency"]["palette_missing"] = sorted(exp - common_colors)
    if cfg.get("expected_fonts"):
        expf = set(cfg["expected_fonts"])
        report["consistency"]["font_match"] = sorted(expf & common_fonts)
        report["consistency"]["font_missing"] = sorted(expf - common_fonts)

    node_changed = [p for p in parsed if p.get("node_count_diff")]
    report["consistency"]["figures_with_node_count_change"] = [p["id"] for p in node_changed]
    report["consistency"]["figures_needing_visual_check"] = [p["id"] for p in parsed if p.get("needs_visual_check")]

    # 字号硬底线：SVG 里 <12（px/pt/无单位）的标签字号 → 提示可能不可读
    def _font_num(s):
        m = re.match(r"\s*([0-9.]+)\s*(px|pt)?\s*$", s)
        return float(m.group(1)) if m else None
    small_font_figs = []
    for p in parsed:
        nums = [x for x in (_font_num(s) for s in p.get("font_sizes", [])) if x is not None]
        if nums and min(nums) < 12:
            small_font_figs.append(p["id"])
    report["consistency"]["figures_with_small_font"] = small_font_figs

    # 色相数量：>5 提示可能过度（rainbow 风格）
    n_hues = len(common_colors)
    report["consistency"]["palette_hue_count"] = n_hues
    report["consistency"]["palette_hue_warning"] = n_hues > 5

    with open(os.path.join(outdir, "style_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"figures": len(existing), "common_colors": sorted(common_colors),
                      "common_fonts": sorted(common_fonts),
                      "node_changed": report["consistency"]["figures_with_node_count_change"],
                      "small_font": small_font_figs,
                      "palette_hue_warning": n_hues > 5},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
