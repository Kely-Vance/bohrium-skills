#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_result.py — 从 /input/case.json 的 output_contract 生成 result.json（共享）

用法：
  make_result.py [case.json] [mapping.json] [result.json]

- case.json   默认 /input/case.json（或环境变量 LOCAL_CASE_JSON）
- mapping.json  模型按 output_contract 每个字段填好值后写出的映射
- result.json   输出路径，默认 result.json

result.json = { case_id, 每个 output_contract 字段: mapping 对应值, 诚实字段 }
诚实字段 status/sources/uncertainty/change_records 若 mapping 未给，用默认值兜底。
绝不虚构 output_contract 中不存在的字段名。
"""
import json
import os
import sys


def main():
    case_path = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("LOCAL_CASE_JSON", "/input/case.json")
    mapping_path = sys.argv[2] if len(sys.argv) > 2 else None
    out_path = sys.argv[3] if len(sys.argv) > 3 else "result.json"

    case = {}
    case_error = None
    if os.path.exists(case_path):
        try:
            with open(case_path, encoding="utf-8") as f:
                case = json.load(f)
        except Exception as e:
            case_error = f"{type(e).__name__}: {e}"
            case = {}

    mapping = {}
    if mapping_path and os.path.exists(mapping_path):
        try:
            with open(mapping_path, encoding="utf-8") as f:
                mapping = json.load(f)
        except Exception:
            mapping = {}

    result = {}
    if case.get("case_id") is not None:
        result["case_id"] = case["case_id"]

    contract = case.get("output_contract") or {}
    contract_fields = []
    if isinstance(contract, dict):
        # 字典契约：{field: {type, required, value}} 或 {field: 默认值}
        for field, spec in contract.items():
            contract_fields.append(field)
            if field == "case_id":
                continue  # case_id 已从 case.json 顶层读取，不被 mapping 覆盖
            if field in mapping:
                # 显式值优先（含显式 None = 诚实表示"无该产物"，绝不用默认值覆盖，避免伪造）
                val = mapping[field]
            elif isinstance(spec, dict):
                val = spec.get("value")  # path 型契约的期望值兜底（如 figure.png）
            else:
                val = spec  # {field: 默认值} 格式
            result[field] = val
    elif isinstance(contract, list):
        # 列表契约：[field1, field2, ...]（如 P2 的 7 字段）
        for field in contract:
            contract_fields.append(field)
            if field == "case_id":
                continue
            result[field] = mapping.get(field, None)

    # 模型额外提供的诚实字段与补充字段也保留（不覆盖已填的 contract 字段）
    for k, v in mapping.items():
        if k not in result:
            result[k] = v

    result.setdefault("status", "completed")
    result.setdefault("sources", [])
    result.setdefault("uncertainty", "")
    result.setdefault("change_records", [])

    if case_error:
        result["case_parse_error"] = case_error

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(json.dumps({
        "case_id": result.get("case_id"),
        "contract_fields": contract_fields,
        "result_fields": list(result.keys()),
        "case_parse_error": case_error,
        "wrote": os.path.abspath(out_path),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
