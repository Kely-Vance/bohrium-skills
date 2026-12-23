#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_workorder.py — 清洗工单核对（D1）

把工单逐条翻译成规范化清单，与 clean_report.json 的实际动作逐条比对，报告哪些工单项已覆盖、哪些漏做。

用法：
  verify_workorder.py <workorder_items.json> <clean_report.json> [--out DIR]

workorder_items.json（由模型按工单翻译，action 用下方标准名）：
[
  {"action": "sentinel_to_nan", "column": "浓度"},
  {"action": "deduplicate", "keys": ["样品编号"]},
  {"action": "convert_unit", "column": "浓度", "factor": 1000}
]

标准 action 名（对应 sci_data.py clean 的输出）：
  sentinel_to_nan / numeric_sentinel_to_nan / drop_column / drop_rows_with_missing /
  fill_missing / drop_outliers / winsorize / flag_outliers / deduplicate /
  convert_unit / convert_type

产出 workorder_check.json；退出码 0（报告），但 uncovered 清单非空时打印 UNCOVERED。
"""
import json
import os
import sys

ALIASES = {
    "sentinel": "sentinel_to_nan", "哨兵": "sentinel_to_nan",
    "numeric_sentinel": "numeric_sentinel_to_nan", "数值哨兵": "numeric_sentinel_to_nan",
    "missing_drop_rows": "drop_rows_with_missing", "缺失删行": "drop_rows_with_missing",
    "missing_fill": "fill_missing", "缺失填补": "fill_missing",
    "drop_col": "drop_column", "删列": "drop_column",
    "outlier_drop": "drop_outliers", "outlier_winsorize": "winsorize", "outlier_flag": "flag_outliers",
    "异常剔除": "drop_outliers", "异常盖帽": "winsorize", "异常标记": "flag_outliers",
    "dedup": "deduplicate", "去重": "deduplicate", "重复": "deduplicate",
    "unit": "convert_unit", "单位": "convert_unit", "convert": "convert_unit",
    "type": "convert_type", "类型": "convert_type",
}


def _canon(action):
    a = str(action).strip().lower()
    if a in ALIASES:
        return ALIASES[a]
    return a


def _match_item(item, report_actions):
    want = _canon(item.get("action", ""))
    col = item.get("column")
    keys = item.get("keys")
    for act in report_actions:
        got = str(act.get("action", "")).lower()
        if want != got:
            continue
        if col is not None:
            if act.get("column") not in (col, None):
                continue
        if keys is not None:
            if act.get("keys") is not None and set(keys) != set(act.get("keys", [])):
                continue
        return act
    return None


def main():
    work_path, report_path = sys.argv[1], sys.argv[2]
    outdir = sys.argv[3] if len(sys.argv) > 3 else os.path.dirname(os.path.abspath(report_path))
    os.makedirs(outdir, exist_ok=True)

    with open(work_path, encoding="utf-8") as f:
        work = json.load(f)
    with open(report_path, encoding="utf-8") as f:
        report = json.load(f)

    items = work if isinstance(work, list) else work.get("items", [])
    actions = report.get("actions", [])

    covered, uncovered = [], []
    for it in items:
        m = _match_item(it, actions)
        if m is None:
            uncovered.append(it)
        else:
            covered.append({"item": it, "matched": m})

    out = {
        "workorder_items": len(items),
        "covered": len(covered),
        "uncovered": len(uncovered),
        "covered_items": covered,
        "uncovered_items": uncovered,
    }
    with open(os.path.join(outdir, "workorder_check.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(json.dumps({"items": len(items), "covered": len(covered), "uncovered": len(uncovered)}, ensure_ascii=False))
    if uncovered:
        print("UNCOVERED:")
        for u in uncovered:
            print("  -", json.dumps(u, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
