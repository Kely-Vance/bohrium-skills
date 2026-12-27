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
    factor = item.get("factor")
    for act in report_actions:
        got = str(act.get("action", "")).lower()
        if want != got:
            continue
        # column 核对：工单指定列时，报告动作必须作用于同一列（缺失列视为未指明，不匹配）
        if col is not None and act.get("column") != col:
            continue
        # keys 核对：工单指定主键时，报告必须同集合；整行去重(keys=None)与指定主键语义不同，不匹配
        if keys is not None:
            act_keys = act.get("keys")
            if act_keys is None or set(keys) != set(act_keys):
                continue
        # factor 核对：工单指定换算系数时，报告必须数值一致（浮点容差），防止"换算错量级仍判覆盖"
        if factor is not None:
            act_factor = act.get("factor")
            try:
                if act_factor is None or abs(float(act_factor) - float(factor)) > 1e-9 * max(1.0, abs(float(factor))):
                    continue
            except (TypeError, ValueError):
                continue
        return act
    return None


def main():
    if len(sys.argv) < 3:
        print("用法: verify_workorder.py <workorder_items.json> <clean_report.json> [--out DIR]", file=sys.stderr)
        return 2
    work_path, report_path = sys.argv[1], sys.argv[2]
    outdir = sys.argv[3] if len(sys.argv) > 3 else os.path.dirname(os.path.abspath(report_path))
    os.makedirs(outdir, exist_ok=True)

    with open(work_path, encoding="utf-8") as f:
        try:
            work = json.load(f)
        except Exception as e:
            print(json.dumps({"error": f"工单文件无法解析: {type(e).__name__}: {e}"}, ensure_ascii=False))
            return 1
    with open(report_path, encoding="utf-8") as f:
        try:
            report = json.load(f)
        except Exception as e:
            print(json.dumps({"error": f"清洗报告无法解析: {type(e).__name__}: {e}"}, ensure_ascii=False))
            return 1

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


def self_test():
    import tempfile
    d = tempfile.mkdtemp(prefix="vw_")
    # 红蓝回归：factor 错量级必须 uncovered
    assert _match_item({"action": "convert_unit", "column": "浓度", "factor": 1000},
                       [{"action": "convert_unit", "column": "浓度", "factor": 0.001}]) is None, \
        "factor 错量级应判定 uncovered"
    # 红蓝回归：factor 一致应 covered
    assert _match_item({"action": "convert_unit", "column": "浓度", "factor": 1000},
                       [{"action": "convert_unit", "column": "浓度", "factor": 1000.0}]) is not None, \
        "factor 一致应 covered"
    # 红蓝回归：指定主键 vs 整行去重不匹配
    assert _match_item({"action": "deduplicate", "keys": ["id"]},
                       [{"action": "deduplicate", "keys": None}]) is None, \
        "指定主键与整行去重语义不同，应 uncovered"
    # 红蓝回归：中文别名映射
    assert _match_item({"action": "去重", "keys": ["id"]},
                       [{"action": "deduplicate", "keys": ["id"]}]) is not None, \
        "中文别名应映射并 covered"
    print("SELF_TEST PASS")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--self-test":
        sys.exit(self_test())
    sys.exit(main())
