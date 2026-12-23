#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfcheck.py — 结果自检（统一，覆盖全部 10 题，作为每个案例的收尾一步）

用法：
  selfcheck.py <result.json> [--case case.json] [--base DIR]

检查项：
  1. contract_complete —— case.json 的 output_contract 每个字段在 result.json 里非空；
  2. files_exist —— result.json 里所有「形如文件路径」的字符串，相对 --base 解析后真实存在；
  3. save_by_value —— --base 下每个中间 JSON（stats/clean_report/preflight/style_report/
     label_check/build_report…），若 result.json 有同名字段，则其内容与中间文件一致。

产出 selfcheck.json，并打印汇总（pass / fail / warn 三类清单）。退出码恒为 0（这是报告，不是门槛）。
"""
import argparse
import json
import os
import re
import sys

EXT_RE = re.compile(r"\.(csv|json|png|jpe?g|svg|pdf|pptx|tiff?|eps|txt|md|zip|html)$", re.IGNORECASE)
PATHISH_RE = re.compile(r"^(/|\./|\.\./|[A-Za-z]:[\\/])|[A-Za-z0-9_./\\-]+\.(csv|json|png|jpe?g|svg|pdf|pptx|tiff?|eps|txt|md)$")


def _deep_equal(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a.keys()) != set(b.keys()):
            return False
        return all(_deep_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return False
        return all(_deep_equal(x, y) for x, y in zip(a, b))
    return a == b


def _walk(o, path=""):
    """递归产出 (路径, 值)。"""
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, o


def _is_empty(v, spec=None):
    """字段是否未填：None 或空字符串恒为空；空 list/dict 仅当契约类型为 path/text/string 时算空
    （如 exceptions=[] 是诚实答案"无异常"，不算未填）。"""
    if v is None:
        return True
    if isinstance(v, str) and len(v) == 0:
        return True
    if isinstance(v, (list, dict)) and len(v) == 0:
        t = spec.get("type") if isinstance(spec, dict) else None
        return t in ("path", "file", "text", "string", "str")
    return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("result")
    ap.add_argument("--case", default=None)
    ap.add_argument("--base", default=None)
    args = ap.parse_args(argv)

    try:
        with open(args.result, encoding="utf-8") as f:
            result = json.load(f)
    except Exception as e:
        # result.json 损坏：如实报告，不崩溃（自检是报告不是门槛）
        report = {"result": os.path.abspath(args.result), "base": os.path.abspath(args.base or ""),
                  "fail": [f"result_json_parse_error: {type(e).__name__}: {e}"],
                  "pass": [], "warn": [],
                  "summary": {"n_pass": 0, "n_fail": 1, "n_warn": 0}}
        out = os.path.join(args.base or ".", "selfcheck.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(json.dumps(report["summary"], ensure_ascii=False))
        print("FAIL:")
        for x in report["fail"]:
            print("  -", x)
        return 0
    result_dir = os.path.dirname(os.path.abspath(args.result))
    base = args.base or result_dir

    fail, warn, ok = [], [], []

    # 1) contract_complete
    case = None
    case_path = args.case or os.environ.get("LOCAL_CASE_JSON", "/input/case.json")
    if os.path.exists(case_path):
        try:
            with open(case_path, encoding="utf-8") as f:
                case = json.load(f)
        except Exception:
            pass
    contract = (case or {}).get("output_contract")
    if isinstance(contract, dict) and contract:
        for field in contract:
            v = result.get(field)
            spec = contract[field] if isinstance(contract[field], dict) else None
            if _is_empty(v, spec):
                fail.append(f"contract_field_empty: {field}")
            else:
                ok.append(f"contract_field_ok: {field}")
        missing = [f for f in contract if f not in result]
        for m in missing:
            fail.append(f"contract_field_missing: {m}")
    elif isinstance(contract, list) and contract:
        for field in contract:
            if _is_empty(result.get(field)):
                fail.append(f"contract_field_empty: {field}")
    else:
        warn.append("no_output_contract_found (case.json 未提供或无 output_contract)")

    # 2) files_exist
    for path, v in _walk(result):
        if isinstance(v, str) and PATHISH_RE.search(v) and not v.startswith("http"):
            # 跳过纯数字/单位等误匹配：要求路径字符串含 '.' 或 '/' 或 '\\'
            if "/" not in v and "\\" not in v and "./" not in v and ".." not in v and os.sep not in v:
                # 仅当以已知扩展名结尾且不含空格时才当路径
                if not EXT_RE.search(v):
                    continue
            p = v if os.path.isabs(v) else os.path.join(base, v)
            if os.path.exists(p):
                ok.append(f"file_exists: {v}")
            else:
                fail.append(f"file_missing: {v} (at {path})")

    # 3) save_by_value：中间 JSON 的数值叶子应能在 result 中复现（不依赖字段名）
    def _leaves(o):
        s = set()
        if isinstance(o, dict):
            for v in o.values():
                s |= _leaves(v)
        elif isinstance(o, list):
            for v in o:
                s |= _leaves(v)
        else:
            s.add(repr(o))
        return s

    def _is_num_repr(x):
        try:
            float(x)
            return True
        except (ValueError, TypeError):
            return False

    if os.path.isdir(base):
        result_leaves = _leaves(result)
        for fn in sorted(os.listdir(base)):
            if not fn.endswith(".json"):
                continue
            fp = os.path.join(base, fn)
            if os.path.abspath(fp) == os.path.abspath(args.result) or fn == "selfcheck.json":
                continue
            try:
                with open(fp, encoding="utf-8") as f:
                    content = json.load(f)
            except Exception:
                continue
            stem = fn[:-5]
            # 精确：result 中若有同名字段且为 dict/list，必须与中间文件一致
            for k in result.keys():
                if k.lower().replace("_", "").replace("-", "") == stem.lower().replace("_", "").replace("-", ""):
                    rv = result[k]
                    if isinstance(rv, (dict, list)) and not _deep_equal(rv, content):
                        fail.append(f"save_by_value_mismatch: {stem} (字段 {k} 与中间文件不一致)")
                    break
            # 数值叶子复现：中间文件的数值应出现在 result（改写/遗漏会被发现）
            missing_num = [x for x in (_leaves(content) - result_leaves) if _is_num_repr(x)]
            if missing_num:
                warn.append(f"save_by_value_numeric_missing: {stem} ({len(missing_num)} 个数值未在 result 复现)")
            else:
                ok.append(f"save_by_value_ok: {stem}")

    report = {
        "result": os.path.abspath(args.result),
        "base": os.path.abspath(base),
        "pass": sorted(set(ok)),
        "fail": sorted(set(fail)),
        "warn": sorted(set(warn)),
        "summary": {"n_pass": len(set(ok)), "n_fail": len(set(fail)), "n_warn": len(set(warn))},
    }
    out = os.path.join(base, "selfcheck.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report["summary"], ensure_ascii=False))
    if fail:
        print("FAIL:")
        for x in sorted(set(fail)):
            print("  -", x)
    if warn:
        print("WARN:")
        for x in sorted(set(warn)):
            print("  -", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
