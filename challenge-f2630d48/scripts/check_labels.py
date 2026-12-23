#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_labels.py — 文字修正标签核对（F2 G04 文字修正与中英双语排版）

核对生成图上的目标文字是否与给定正确文本/对照表一致、语言版本是否符合要求，
并对原图与生成图做像素差异提示（非目标区域应尽量保持不变）。

用法：
  check_labels.py <mapping.json> <outdir>
mapping.json:
{
  "required_language": "zh | en | bilingual",      # 案例要求的语言版本
  "labels": [
    {"id": "L1", "expected": "准确的替换文字", "actual": "生成图上的文字", "region": "左上"},
    ...
  ],
  "original_image": "orig.png",   # 可选
  "generated_image": "gen.png"    # 可选
}
产出 outdir/labels_check.json
"""
import json
import os
import re
import sys

_HAN = re.compile(r"[\u4e00-\u9fff]")
_LATIN = re.compile(r"[A-Za-z]")


def _lang_of(s):
    s = str(s or "")
    has_han = bool(_HAN.search(s))
    has_latin = bool(_LATIN.search(s))
    if has_han and has_latin:
        return "bilingual"
    if has_han:
        return "zh"
    if has_latin:
        return "en"
    return "other"


def _match(expected, actual):
    e = str(expected or "").strip()
    a = str(actual or "").strip()
    if not e:
        return "expected_empty"
    if e == a:
        return "exact"
    if e in a or a in e:
        return "contains"
    return "mismatch"


def _lang_ok(actual, required):
    if required == "bilingual":
        return _lang_of(actual) in ("bilingual",)
    return _lang_of(actual) == required or _lang_of(actual) == "other"


def _pixel_diff(orig, gen):
    if not orig or not gen or not (os.path.exists(orig) and os.path.exists(gen)):
        return None
    try:
        from PIL import Image
    except Exception:
        return {"error": "PIL 不可用"}
    a = Image.open(orig).convert("L").resize((256, 256))
    b = Image.open(gen).convert("L").resize((256, 256))
    import numpy as np
    aa, bb = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    mae = float(np.abs(aa - bb).mean())
    changed = float((np.abs(aa - bb) > 30).mean())
    return {"mean_abs_diff": round(mae, 2), "changed_pixel_ratio": round(changed, 4),
            "note": "图像生成模型可能整体轻微偏移像素，此值仅作非目标区域是否大幅改动的粗略提示，非硬性判定"}


def main():
    if len(sys.argv) < 3:
        print("用法: check_labels.py <mapping.json> <outdir>", file=sys.stderr)
        return 2
    cfg_path, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)

    required = cfg.get("required_language")
    labels = cfg.get("labels", [])
    if not isinstance(labels, list):
        labels = []
        parse_note = f"labels 不是列表（{str(cfg.get('labels'))[:40]}），按空列表处理"
    else:
        parse_note = None
    rows = []
    n_exact = n_mismatch = 0
    for lab in labels:
        e, a = lab.get("expected", ""), lab.get("actual", "")
        m = _match(e, a)
        lk = _lang_ok(a, required) if required else None
        if m == "exact":
            n_exact += 1
        elif m in ("mismatch",):
            n_mismatch += 1
        rows.append({"id": lab.get("id"), "region": lab.get("region"), "match": m,
                     "language": _lang_of(a), "language_ok": lk,
                     "expected": e, "actual": a})

    report = {
        "required_language": required,
        "labels": rows,
        "summary": {
            "n_labels": len(rows),
            "n_exact": n_exact,
            "n_contains": sum(1 for r in rows if r["match"] == "contains"),
            "n_mismatch": n_mismatch,
            "n_language_violation": sum(1 for r in rows if r["language_ok"] is False),
        },
    }
    if parse_note:
        report["parse_note"] = parse_note
    diff = _pixel_diff(cfg.get("original_image"), cfg.get("generated_image"))
    if diff is not None:
        report["pixel_diff"] = diff

    with open(os.path.join(outdir, "labels_check.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
