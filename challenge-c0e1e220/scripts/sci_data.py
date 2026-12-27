#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sci_data.py — 科研数据分析共享底座（D1 清洗 / D2 统计 / D3 可视化 / D4 多步骤）

确定性工具，弱模型只负责调用与解读。所有数值由脚本精确计算，所有报告如实记录
口径与不确定项，绝不静默丢数据、绝不编造结论。

依赖：标准库 + pandas + numpy + scipy + matplotlib（运行时 scientific-python 自带）。

子命令：
  inspect <path>                     数据加载与结构检查（CSV/SQLite/JSON）
  clean   <path> <rules.json> <out>  按规则清洗，输出 cleaned.csv + clean_report.json
  stats   <path> <plan.json> <out>   描述/组间比较/相关，输出 stats.json
  plot    <path> <plan.json> <out>   出图，输出 figure.svg + figure.png + caption.txt
  --self-test
"""

import argparse
import json
import os
import sqlite3
import sys

import numpy as np
import pandas as pd
from scipy import stats as sps

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

# 发表级导出：PDF/EPS 内嵌 TrueType 字体；负号用 ASCII；中文字体自适应
matplotlib.rcParams["pdf.fonttype"] = 42
matplotlib.rcParams["ps.fonttype"] = 42
matplotlib.rcParams["axes.unicode_minus"] = False

_CJK_PREFER = [
    "Noto Sans CJK SC", "Noto Sans CJK", "Source Han Sans SC", "Source Han Sans CN",
    "WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "SimHei", "Microsoft YaHei",
    "AR PL UMing CN", "Droid Sans Fallback",
]


def _setup_fonts():
    """尽力加载 CJK 字体，避免中文乱码；找不到时返回 None（脚本仍可用 DejaVu）。"""
    try:
        available = {f.name for f in fm.fontManager.ttflist}
    except Exception:
        return None
    for name in _CJK_PREFER:
        if name in available:
            matplotlib.rcParams["font.family"] = [name, "DejaVu Sans"]
            matplotlib.rcParams["font.sans-serif"] = [name, "DejaVu Sans"]
            return name
    return None


_CJK_FONT = _setup_fonts()


# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------

SENTINELS = ["", "na", "n/a", "nan", "null", "none", "-999", "-9999", "missing", ".", "未检测", "未检出"]

# 大小写不敏感的 ASCII 缺失标记 + 精确匹配的数值/中文哨兵（正则，整值匹配）
_SENTINEL_MAP = {r"(?i)^(na|n/a|nan|null|none|missing|\.)$": np.nan,
                 r"^-999$": np.nan, r"^-9999$": np.nan,
                 r"^未检测$": np.nan, r"^未检出$": np.nan}


def _replace_sentinels(s):
    """把缺失标记（大小写不敏感）替换为 NaN；空串单独精确处理。"""
    s = s.str.strip()
    s = s.replace(_SENTINEL_MAP, regex=True)
    return s.replace("", np.nan)


def load_dataframe(path):
    """自动识别 CSV / SQLite / JSON，返回 (df, meta)。"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".sqlite", ".sqlite3", ".db"):
        return _load_sqlite(path)
    if ext == ".json":
        return _load_json(path)
    return _load_csv(path)


def _load_csv(path):
    meta = {"kind": "csv", "path": path}
    # 尝试常见编码
    df = None
    for enc in ("utf-8", "utf-8-sig", "gbk", "gb18030", "latin-1"):
        try:
            df = pd.read_csv(path, encoding=enc)
            meta["encoding"] = enc
            break
        except pd.errors.EmptyDataError:
            # 空文件/无列：返回空 DataFrame，由调用方如实报告，不崩溃
            df = pd.DataFrame()
            meta["encoding"] = enc
            meta["empty"] = True
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    if df is None:
        # 最后尝试：忽略错误读
        df = pd.read_csv(path, encoding="latin-1", errors="replace")
        meta["encoding"] = "latin-1(replaced)"
    if df.shape[0] == 0 or df.shape[1] == 0:
        # 空表/无列：返回空 DataFrame 并标记，由调用方如实报告，不崩溃
        meta["empty"] = True
        return df, meta
    # 单列无分隔时按空白/分号切分
    if df.shape[1] == 1:
        first = str(df.iloc[0, 0])
        if ";" in first or "\t" in first or (" " in first and "," not in first):
            sep = ";" if ";" in first else ("\t" if "\t" in first else r"\s+")
            df = pd.read_csv(path, sep=sep, encoding=meta.get("encoding", "utf-8"), engine="python")
            meta["sep"] = sep
    return _coerce_dtypes(df, meta), meta


def _coerce_dtypes(df, meta=None):
    """把明显是数值的列转成数值；含非数值标签（trace/<LOD 等）的列保留 object 交给 clean 记录。
    仅当「所有非缺失标记的值都可转数值」时才整体转换，绝不静默丢弃非数值标签。"""
    notes = []
    for c in list(df.columns):
        if df[c].dtype == object:
            s = df[c].astype(str).str.strip()
            s2 = _replace_sentinels(s)
            numeric = pd.to_numeric(s2, errors="coerce")
            non_empty = s2.notna() & (s2 != "")
            if non_empty.any() and numeric[non_empty].notna().all():
                n_before = int(df[c].isna().sum())
                df[c] = numeric
                n_after = int(df[c].isna().sum())
                if n_after > n_before:
                    notes.append({"action": "load_sentinel_to_nan", "column": c, "rows": n_after - n_before})
    if meta is not None:
        meta["load_notes"] = notes
    return df


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    if isinstance(obj, list):
        df = pd.DataFrame(obj)
    elif isinstance(obj, dict) and any(isinstance(v, list) for v in obj.values()):
        df = pd.DataFrame(obj)
    else:
        raise ValueError("JSON 无法直接转为表格，需指定 records 结构")
    meta = {"kind": "json", "path": path}
    return _coerce_dtypes(df, meta), meta


def _load_sqlite(path):
    con = sqlite3.connect(path)
    tables = pd.read_sql("SELECT name FROM sqlite_master WHERE type='table'", con)
    meta = {"kind": "sqlite", "path": path, "tables": tables["name"].tolist()}
    if tables.empty:
        con.close()
        raise ValueError("SQLite 无表")
    tbl = tables["name"].iloc[0]
    df = pd.read_sql(f"SELECT * FROM \"{tbl}\"", con)
    con.close()
    return _coerce_dtypes(df, meta), meta


# ---------------------------------------------------------------------------
# inspect
# ---------------------------------------------------------------------------

def inspect(path):
    df, meta = load_dataframe(path)
    info = {
        "path": meta["path"],
        "kind": meta["kind"],
        "tables": meta.get("tables"),
        "shape": [int(df.shape[0]), int(df.shape[1])],
        "columns": [],
    }
    for c in df.columns:
        s = df[c]
        col = {
            "name": str(c),
            "dtype": str(s.dtype),
            "n_missing": int(s.isna().sum()),
            "n_unique": int(s.nunique(dropna=True)),
            "missing_ratio": round(float(s.isna().mean()), 4),
        }
        if pd.api.types.is_numeric_dtype(s):
            col["min"] = _num(s.min())
            col["max"] = _num(s.max())
            col["mean"] = _num(s.mean())
            col["std"] = _num(s.std())
        info["columns"].append(col)
    # 重复
    info["n_exact_duplicates"] = int(df.duplicated().sum())
    info["n_rows"] = int(df.shape[0])
    info["n_complete_rows"] = int(df.dropna().shape[0])
    return info, df


def _num(x):
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return None
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        # 6 位有效数字（而非 6 位小数）：极端 p 值如 4.9e-29 不被四舍五入成 0.0，保留科学信息
        return float(f"{float(x):.6g}")
    return x


def _json_safe(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (pd.Timestamp,)):
        return str(o)
    return str(o)


# ---------------------------------------------------------------------------
# clean
# ---------------------------------------------------------------------------

def clean(path, rules, outdir):
    df, meta = load_dataframe(path)
    os.makedirs(outdir, exist_ok=True)
    rules = rules or {}
    report = {"input_shape": [int(df.shape[0]), int(df.shape[1])], "actions": []}
    # 加载期已做的哨兵→NaN 转换（coerce 时发生）如实并入报告，保证报告与结果表一致
    for n in meta.get("load_notes") or []:
        report["actions"].append(n)

    # 1) 哨兵值 → NaN（大小写不敏感的缺失标记）
    sentinel_columns = rules.get("sentinel_columns") or list(df.columns)
    for c in sentinel_columns:
        if c in df.columns and df[c].dtype == object:
            before = int(df[c].isna().sum())
            df[c] = _replace_sentinels(df[c].astype(str).str.strip())
            after = int(df[c].isna().sum())
            if after > before:
                report["actions"].append({"action": "sentinel_to_nan", "column": c, "rows": after - before})
            # 整列可转才转数值；含 'trace'/'<LOD' 等非数值标签时保留原列并如实记录（不静默丢掉）
            try:
                df[c] = pd.to_numeric(df[c])
            except (ValueError, TypeError):
                n_flag = int((df[c].notna() & pd.to_numeric(df[c], errors="coerce").isna()).sum())
                if n_flag:
                    report["actions"].append({"action": "flag_non_numeric", "column": c, "rows": n_flag})

    # 1b) 数值哨兵（如 -999/9999 表示缺失），仅当规则显式指定时应用，避免误伤真值
    for c, vals in (rules.get("numeric_sentinels") or {}).items():
        if c not in df.columns or not pd.api.types.is_numeric_dtype(df[c]):
            continue
        for s in (vals if isinstance(vals, list) else [vals]):
            # 字符串哨兵在数值列上先转数值再比较（"-999" → -999.0），转不动则如实记录
            try:
                snum = s if isinstance(s, (int, float)) else float(s)
            except (TypeError, ValueError):
                report["actions"].append({"action": "numeric_sentinel_skipped", "column": c, "value": s,
                                          "reason": "无法转为数值"})
                continue
            mask = df[c] == snum
            if mask.any():
                df[c] = df[c].mask(mask)
                report["actions"].append({"action": "numeric_sentinel_to_nan", "column": c, "value": s, "rows": int(mask.sum())})

    # 2) 缺失处理
    missing_rule = rules.get("missing") or {}
    if not isinstance(missing_rule, dict):
        missing_rule = {}
    drop_cols = missing_rule.get("drop_columns_if_missing_above", None)
    if drop_cols is not None:
        try:
            drop_th = float(drop_cols)
        except (TypeError, ValueError):
            drop_th = None
            report["actions"].append({"action": "clean_rule_invalid", "rule": "drop_columns_if_missing_above",
                                      "reason": f"阈值无法转数值: {drop_cols!r}"})
        if drop_th is not None:
            for c in list(df.columns):
                if df[c].isna().mean() > drop_th:
                    df = df.drop(columns=[c])
                    report["actions"].append({"action": "drop_column", "column": c, "reason": "missing_ratio_too_high"})
    strategy = missing_rule.get("strategy", "flag_only")  # drop_rows | fill | flag_only
    fill_cols = missing_rule.get("fill_columns") or {}
    if not isinstance(fill_cols, dict):
        report["actions"].append({"action": "fill_unsupported", "reason": "fill_columns 需为 {列: 方法} 对象",
                                  "spec": str(fill_cols)[:60]})
        fill_cols = {}
    if strategy == "drop_rows":
        before = len(df)
        df = df.dropna(subset=missing_rule.get("subset", None))
        report["actions"].append({"action": "drop_rows_with_missing", "rows": before - len(df)})
    elif strategy == "fill":
        for c, spec in fill_cols.items():
            if c not in df.columns or df[c].isna().sum() == 0:
                continue
            method = spec.get("method", "") if isinstance(spec, dict) else spec
            if method not in ("mean", "median", "mode", "ffill", "bfill"):
                # 不认识的填充方式：如实记录，不假报"已填充"
                report["actions"].append({"action": "fill_unsupported", "column": c, "method": str(spec)})
                continue
            if method in ("mean", "median") and not pd.api.types.is_numeric_dtype(df[c]):
                report["actions"].append({"action": "fill_unsupported", "column": c, "method": method,
                                          "reason": "非数值列不能用均值/中位数"})
                continue
            before_missing = int(df[c].isna().sum())
            if method in ("mean", "median"):
                df[c] = df[c].fillna(df[c].mean() if method == "mean" else df[c].median())
            elif method == "mode":
                df[c] = df[c].fillna(df[c].mode().iloc[0] if not df[c].mode().empty else None)
            elif method in ("ffill", "bfill"):
                df[c] = df[c].fillna(method=method)
            report["actions"].append({"action": "fill_missing", "column": c, "method": method, "rows": before_missing})
    # 缺失标记列（flag_only 或任意策略下都记录，并计入 actions 便于字段级核对）
    for c in list(df.columns):
        if df[c].isna().any():
            df[f"{c}__missing"] = df[c].isna().astype(int)
            report["actions"].append({"action": "flag_missing", "column": c, "rows": int(df[c].isna().sum())})
    report["missing_after"] = {str(c): int(df[c].isna().sum()) for c in df.columns if df[c].isna().sum()}

    # 3) 异常值
    outlier_rule = rules.get("outlier") or {}
    if outlier_rule and isinstance(outlier_rule, dict):
        method = outlier_rule.get("method", "iqr")
        action = outlier_rule.get("action", "flag")  # flag | winsorize | drop
        cols = outlier_rule.get("columns") or [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
        if not isinstance(cols, list):
            cols = [cols]
        try:
            k = float(outlier_rule.get("k", 1.5))
        except (TypeError, ValueError):
            k = 1.5
            report["actions"].append({"action": "clean_rule_invalid", "rule": "outlier.k",
                                      "reason": f"k 无法转数值: {outlier_rule.get('k')!r}，按默认 1.5"})
        for c in cols:
            if c not in df.columns or not pd.api.types.is_numeric_dtype(df[c]):
                continue
            if method == "iqr":
                q1, q3 = df[c].quantile(0.25), df[c].quantile(0.75)
                lo, hi = q1 - k * (q3 - q1), q3 + k * (q3 - q1)
            elif method == "zscore":
                mu, sd = df[c].mean(), df[c].std()
                lo, hi = mu - k * sd, mu + k * sd
            elif method == "bounds":
                try:
                    lo = float((outlier_rule.get("lower") or {}).get(c, -np.inf))
                    hi = float((outlier_rule.get("upper") or {}).get(c, np.inf))
                except (TypeError, ValueError, AttributeError):
                    report["actions"].append({"action": "clean_rule_invalid", "rule": "outlier.bounds",
                                              "column": c, "reason": "lower/upper 无法转数值，已跳过"})
                    continue
            else:
                continue
            mask = (df[c] < lo) | (df[c] > hi)
            n = int(mask.sum())
            if n == 0:
                continue
            if action == "drop":
                df = df[~mask]
                report["actions"].append({"action": "drop_outliers", "column": c, "rows": n, "method": method})
            elif action == "winsorize":
                # 缩尾 = 把越界值夹到 lo/hi，而不是置 NaN
                df.loc[df[c] < lo, c] = lo
                df.loc[df[c] > hi, c] = hi
                report["actions"].append({"action": "winsorize", "column": c, "rows": n, "method": method,
                                          "bounds": [_num(lo), _num(hi)]})
            else:
                df[f"{c}__outlier"] = mask.astype(int)
                report["actions"].append({"action": "flag_outliers", "column": c, "rows": n, "method": method,
                                          "bounds": [_num(lo), _num(hi)]})

    # 4) 去重
    dedup_rule = rules.get("deduplicate") or {}
    if dedup_rule:
        keys = dedup_rule.get("keys")  # None → 整行
        keep = dedup_rule.get("keep", "first")
        before = len(df)
        if keys:
            missing = [k for k in keys if k not in df.columns]
            if missing:
                # 键引用被删列：如实记录，不崩溃
                report["actions"].append({"action": "dedup_skipped", "keys": keys,
                                          "reason": f"键列不存在: {missing}"})
            else:
                df = df.drop_duplicates(subset=keys, keep=keep)
                report["actions"].append({"action": "deduplicate", "keys": keys, "rows": before - len(df)})
        else:
            df = df.drop_duplicates(keep=keep)
            report["actions"].append({"action": "deduplicate", "keys": None, "rows": before - len(df)})

    # 5) 单位/类型转换（含非数值标签时绝不整体 coerce，避免静默丢信息）
    convert_rule = rules.get("convert") or {}
    if isinstance(convert_rule, dict):
        for c, spec in convert_rule.items():
            if c not in df.columns or not isinstance(spec, dict):
                continue
            factor = spec.get("factor")
            if factor:
                try:
                    factor_f = float(factor)
                except (TypeError, ValueError):
                    report["actions"].append({"action": "convert_skipped", "column": c,
                                              "reason": f"factor 无法转数值: {factor!r}"})
                    factor_f = None
                if factor_f is not None:
                    num = pd.to_numeric(df[c], errors="coerce")
                    n_lost = int((df[c].notna() & num.isna()).sum())
                    if n_lost:
                        report["actions"].append({"action": "convert_skipped", "column": c, "rows": n_lost,
                                                  "reason": "含无法转数值的标签（如 trace/<LOD），未整体换算"})
                    else:
                        df[c] = num * factor_f
                        report["actions"].append({"action": "convert_unit", "column": c, "factor": factor})
            target = spec.get("to_type")
            if target == "datetime":
                dt = pd.to_datetime(df[c], errors="coerce")
                n_lost = int((df[c].notna() & dt.isna()).sum())
                if n_lost:
                    report["actions"].append({"action": "convert_skipped", "column": c, "rows": n_lost,
                                              "reason": "存在无法解析的日期/格式不统一"})
                else:
                    df[c] = dt
                    report["actions"].append({"action": "convert_type", "column": c, "to": "datetime"})
            elif target == "numeric":
                num = pd.to_numeric(df[c], errors="coerce")
                n_lost = int((df[c].notna() & num.isna()).sum())
                if n_lost:
                    report["actions"].append({"action": "convert_skipped", "column": c, "rows": n_lost,
                                              "reason": "含无法转数值的标签"})
                else:
                    df[c] = num
                    report["actions"].append({"action": "convert_type", "column": c, "to": "numeric"})

    report["output_shape"] = [int(df.shape[0]), int(df.shape[1])]
    report["output_columns"] = [str(c) for c in df.columns]
    out_csv = os.path.join(outdir, "cleaned.csv")
    df.to_csv(out_csv, index=False)
    with open(os.path.join(outdir, "clean_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=_json_safe)
    return out_csv, report


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------

def _describe_col(s):
    out = {
        "n": int(s.notna().sum()),
        "n_missing": int(s.isna().sum()),
        "mean": _num(s.mean()) if pd.api.types.is_numeric_dtype(s) else None,
        "std": _num(s.std(ddof=1)) if pd.api.types.is_numeric_dtype(s) else None,
        "median": _num(s.median()) if pd.api.types.is_numeric_dtype(s) else None,
        "min": _num(s.min()) if pd.api.types.is_numeric_dtype(s) else None,
        "max": _num(s.max()) if pd.api.types.is_numeric_dtype(s) else None,
        "q1": _num(s.quantile(0.25)) if pd.api.types.is_numeric_dtype(s) else None,
        "q3": _num(s.quantile(0.75)) if pd.api.types.is_numeric_dtype(s) else None,
    }
    if pd.api.types.is_numeric_dtype(s):
        x = s.dropna()
        if len(x) >= 3:
            out["skewness"] = _num(float(sps.skew(x)))
            out["kurtosis"] = _num(float(sps.kurtosis(x)))
        if len(x) >= 3 and len(x) <= 5000:
            out["shapiro_w"], out["shapiro_p"] = _num(float(sps.shapiro(x)[0])), _num(float(sps.shapiro(x)[1]))
    return out


def _normality(x):
    x = pd.Series(x).dropna()
    if len(x) < 3:
        return {"test": "shapiro", "w": None, "p": None, "normal": None, "note": "样本量不足"}
    if x.nunique() <= 1:
        return {"test": "shapiro", "w": None, "p": None, "normal": None, "note": "常量列，无法判断正态性"}
    w, p = sps.shapiro(x) if len(x) <= 5000 else (None, None)
    if w is None:
        stat, p = sps.normaltest(x)
        return {"test": "normaltest", "stat": _num(float(stat)), "p": _num(float(p)), "normal": bool(p > 0.05)}
    return {"test": "shapiro", "w": _num(float(w)), "p": _num(float(p)), "normal": bool(p > 0.05)}


def _cohens_d(a, b):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    na, nb = len(a), len(b)
    sp = np.sqrt(((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2))
    return float((a.mean() - b.mean()) / sp) if sp > 0 else None


def _cohens_d_ci(d, n1, n2, alpha=0.05):
    """Cohen's d 的近似置信区间（Hedges & Olkin）。"""
    n1, n2 = float(n1), float(n2)
    se = np.sqrt((n1 + n2) / (n1 * n2) + d ** 2 / (2 * (n1 + n2)))
    z = sps.norm.ppf(1 - alpha / 2)
    return {"d": _num(float(d)), "ci_low": _num(float(d - z * se)), "ci_high": _num(float(d + z * se)), "alpha": alpha}


def _rank_biserial_r(u, n1, n2):
    """Mann-Whitney U 的 rank-biserial 相关：r = 1 - 2U/(n1*n2)。"""
    denom = float(n1) * float(n2)
    return float(1 - 2 * u / denom) if denom else None


def _eta2_from_f(f, df_effect, df_err):
    return float((f * df_effect) / (f * df_effect + df_err)) if (f * df_effect + df_err) != 0 else None


def _cramers_v(chi2, n, k):
    """Cramér's V：分类关联强度。k = min(行数, 列数)。"""
    denom = float(n) * float(k - 1)
    return float(np.sqrt(chi2 / denom)) if denom > 0 else None


def _bh_correct(pvals):
    """Benjamini-Hochberg FDR 校正，返回校正后 p 值列表（与输入同序）。"""
    pvals = list(pvals)
    n = len(pvals)
    order = np.argsort(pvals)
    adj = np.ones(n)
    prev = 1.0
    for rank in range(n, 0, -1):
        i = order[rank - 1]
        adj[i] = min(prev, pvals[i] * n / rank)
        prev = adj[i]
    return [float(x) for x in adj]


def compare_two(a, b, paired=False, alpha=0.05):
    a = pd.Series(a).dropna().astype(float)
    b = pd.Series(b).dropna().astype(float)
    out = {"paired": bool(paired), "n_a": int(len(a)), "n_b": int(len(b))}
    if len(a) < 2 or len(b) < 2:
        out.update({"error": "样本量不足"})
        return out
    if paired:
        a, b = a.align(b, join="inner")
        a, b = a.dropna(), b.dropna()
        out["n"] = int(len(a))
    out["normality_a"] = _normality(a)
    out["normality_b"] = _normality(b)
    # 常量组（方差为 0）：差异检验未定义，不能跑 t 检验（会得出误导性 p）
    if not paired and (a.nunique() <= 1 or b.nunique() <= 1):
        out.update({"error": "存在常量组（方差为 0），差异检验未定义",
                    "method": None, "p": None, "significant": None})
        return out
    norm_a = out["normality_a"]["normal"]
    norm_b = out["normality_b"]["normal"]
    # 只有明确判为正态才走参数检验；无法判定（小样本/常量）一律回退非参数
    parametric = norm_a is True and norm_b is True
    if parametric:
        if paired:
            t_res = sps.ttest_rel(a, b)
            t, p = float(t_res.statistic), float(t_res.pvalue)
            out["method"] = "paired_t_test"
            d = _cohens_d(a - b, np.zeros_like(a))
            df_free = int(len(a) - 1)
            # 配对检验的 SE 必须用配对差值的标准差，而不是两组各自的方差
            se = float((a - b).std(ddof=1) / np.sqrt(len(a)))
            ci = _mean_ci((a - b).mean(), se, df_free, alpha)
        else:
            var_p = sps.levene(a, b)[1]
            out["levene_p"] = _num(float(var_p))
            if var_p < 0.05:
                t_res = sps.ttest_ind(a, b, equal_var=False)
                t, p = float(t_res.statistic), float(t_res.pvalue)
                out["method"] = "welch_t_test"
                # Welch 自由度用 Welch–Satterthwaite，不是 n1+n2-2
                df_free = float(t_res.df)
                se = float(np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b)))
            else:
                t_res = sps.ttest_ind(a, b, equal_var=True)
                t, p = float(t_res.statistic), float(t_res.pvalue)
                out["method"] = "independent_t_test"
                df_free = int(len(a) + len(b) - 2)
                # 等方差 t 检验用合并标准差（pooled SE）
                sp = float(np.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2)))
                se = sp * np.sqrt(1 / len(a) + 1 / len(b))
            d = _cohens_d(a, b)
            ci = _mean_ci(a.mean() - b.mean(), se, df_free, alpha)
        out.update({"t": _num(float(t)), "df": _num(float(df_free)), "p": _num(float(p)), "cohens_d": _num(d), "ci_mean_diff": ci})
        if not paired and d is not None:
            out["cohens_d_ci"] = _cohens_d_ci(d, len(a), len(b), alpha)
    else:
        if paired:
            stat, p = sps.wilcoxon(a, b)
            out["method"] = "wilcoxon_signed_rank"
        else:
            stat, p = sps.mannwhitneyu(a, b, alternative="two-sided")
            out["method"] = "mann_whitney_u"
        out.update({"statistic": _num(float(stat)), "p": _num(float(p))})
        if not paired:
            out["rank_biserial_r"] = _num(_rank_biserial_r(stat, len(a), len(b)))
    out["significant"] = bool(p < alpha)
    return out


def _mean_ci(m, se, df, alpha=0.05):
    t = sps.t.ppf(1 - alpha / 2, df)
    return {"mean_diff": _num(float(m)), "ci_low": _num(float(m - t * se)), "ci_high": _num(float(m + t * se)), "alpha": alpha}


def compare_multi(groups, alpha=0.05):
    groups = {k: pd.Series(v).dropna().astype(float) for k, v in groups.items() if len(pd.Series(v).dropna()) >= 2}
    out = {"groups": {k: int(len(v)) for k, v in groups.items()}}
    if len(groups) < 2:
        out["error"] = "分组不足"
        return out
    arrs = list(groups.values())
    const = [str(k) for k, v in groups.items() if v.nunique() <= 1]
    if const:
        out["note"] = f"常量组 {const}（方差为 0），方差分析假设不成立，请谨慎解读"
        out["constant_groups"] = const
    all_normal = all(_normality(a)["normal"] is True for a in arrs) and not const
    var_p = sps.levene(*arrs)[1] if len(arrs) > 1 else None
    if all_normal:
        f, p = sps.f_oneway(*arrs)
        out["method"] = "one_way_anova"
        out.update({"f": _num(float(f)), "p": _num(float(p)), "levene_p": _num(float(var_p)) if var_p is not None else None})
        out["eta_squared"] = _num(_eta2_from_f(float(f), len(arrs) - 1, sum(len(a) for a in arrs) - len(arrs)))
    else:
        h, p = sps.kruskal(*arrs)
        out["method"] = "kruskal_wallis"
        out.update({"h": _num(float(h)), "p": _num(float(p))})
    out["significant"] = bool(p < alpha)

    # 事后两两比较（仅当组数>2 且总体显著或需要时），含多重比较校正
    keys = list(groups.keys())
    if len(keys) > 2:
        pair_rows = []
        raw_p = []
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                sub = compare_two(groups[keys[i]], groups[keys[j]], paired=False, alpha=alpha)
                pair_rows.append({"a": keys[i], "b": keys[j], "p": sub.get("p"), "method": sub.get("method")})
                raw_p.append(sub.get("p") if sub.get("p") is not None else 1.0)
        if raw_p:
            bonf = [min(1.0, p * len(raw_p)) for p in raw_p]
            bh = _bh_correct(raw_p)
            for k, row in enumerate(pair_rows):
                row["p_bonferroni"] = _num(bonf[k])
                row["p_fdr_bh"] = _num(bh[k])
            out["posthoc_pairs"] = pair_rows
            out["posthoc_note"] = "p_bonferroni 与 p_fdr_bh 为多重比较校正后 p 值"
    return out


def categorical_association(x, y, alpha=0.05):
    """两分类变量的关联：卡方/Fisher + Cramér's V。x、y 为分类序列。"""
    x = pd.Series(x).astype(str).replace("nan", np.nan)
    y = pd.Series(y).astype(str).replace("nan", np.nan)
    tab = pd.crosstab(x, y)
    out = {"table": tab.astype(int).to_dict(), "n": int(tab.values.sum())}
    if tab.values.sum() < 5:
        out["error"] = "样本量不足"
        return out
    if tab.shape == (2, 2):
        odds, p = sps.fisher_exact(tab.values)
        out["method"] = "fisher_exact"
        out.update({"odds_ratio": _num(float(odds)), "p": _num(float(p))})
    else:
        chi2, p, dof, _ = sps.chi2_contingency(tab.values, correction=True)
        out["method"] = "chi_square"
        out.update({"chi2": _num(float(chi2)), "dof": int(dof), "p": _num(float(p)),
                    "cramers_v": _num(_cramers_v(chi2, tab.values.sum(), min(tab.shape)))})
    out["significant"] = bool(p < alpha)
    return out


def correlate(x, y, method="auto", alpha=0.05):
    x = pd.Series(x).dropna().astype(float)
    y = pd.Series(y).dropna().astype(float)
    x, y = x.align(y, join="inner")
    out = {"n": int(len(x))}
    if len(x) < 3:
        out["error"] = "样本量不足"
        return out
    if x.nunique() <= 1 or y.nunique() <= 1:
        out.update({"error": "变量为常量，相关系数未定义", "r": None, "p": None, "significant": None})
        return out
    if method not in ("auto", "pearson", "spearman", "kendall"):
        out["error"] = f"未知相关方法: {method}（可选 auto/pearson/spearman/kendall）"
        return out
    normal = _normality(x)["normal"] is not False and _normality(y)["normal"] is not False
    if method == "pearson" or (method == "auto" and normal):
        r, p = sps.pearsonr(x, y)
        out["method"] = "pearson"
    elif method == "kendall":
        r, p = sps.kendalltau(x, y)
        out["method"] = "kendall"
    else:
        r, p = sps.spearmanr(x, y)
        out["method"] = "spearman"
    out.update({"r": _num(float(r)), "p": _num(float(p)), "significant": bool(p < alpha)})
    return out


def stats(path, plan, outdir):
    df, meta = load_dataframe(path)
    os.makedirs(outdir, exist_ok=True)
    if not isinstance(plan, dict):
        result_note = {"note": f"统计计划不是对象（{str(plan)[:40]}），已忽略"}
        plan = {}
    else:
        result_note = {}
    plan = plan or {}
    result = {"path": meta["path"], "kind": meta["kind"]}
    result.update(result_note)

    # 描述统计
    desc_cols = plan.get("describe_columns") or [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    result["descriptive"] = {str(c): _describe_col(df[c]) for c in desc_cols if c in df.columns}
    missing_desc = [str(c) for c in desc_cols if c not in df.columns]
    if missing_desc:
        result["descriptive_missing_columns"] = missing_desc

    # 组间比较
    if plan.get("compare"):
        cmp = plan["compare"]
        col = cmp.get("column")
        group_col = cmp.get("group_column")
        paired = bool(cmp.get("paired", False))
        groups = cmp.get("groups")
        if (col is not None and col not in df.columns) or (group_col is not None and group_col not in df.columns):
            result["comparison"] = {"error": f"列不存在: column={col}, group_column={group_col}（可用列: {list(df.columns)}）"}
        elif groups and col and not group_col:
            result["comparison"] = {"error": "指定 groups 时必须同时指定 group_column"}
        elif groups and col:
            result["comparison"] = compare_two(df.loc[df[group_col] == groups[0], col], df.loc[df[group_col] == groups[1], col], paired=paired)
        elif col and group_col:
            gvals = [g for g in df[group_col].dropna().unique()]
            if len(gvals) == 2:
                result["comparison"] = compare_two(df.loc[df[group_col] == gvals[0], col], df.loc[df[group_col] == gvals[1], col], paired=paired)
            else:
                result["comparison"] = compare_multi({str(g): df.loc[df[group_col] == g, col] for g in gvals})

    # 相关
    if plan.get("correlate"):
        cr = plan["correlate"]
        if cr.get("x") not in df.columns or cr.get("y") not in df.columns:
            result["correlation"] = {"error": f"列不存在: x={cr.get('x')}, y={cr.get('y')}（可用列: {list(df.columns)}）"}
        else:
            result["correlation"] = correlate(df[cr["x"]], df[cr["y"]], method=cr.get("method", "auto"))

    # 分类关联
    if plan.get("categorical"):
        ct = plan["categorical"]
        if ct.get("x") not in df.columns or ct.get("y") not in df.columns:
            result["categorical_association"] = {"error": f"列不存在: x={ct.get('x')}, y={ct.get('y')}（可用列: {list(df.columns)}）"}
        else:
            result["categorical_association"] = categorical_association(df[ct["x"]], df[ct["y"]])

    with open(os.path.join(outdir, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=_json_safe)
    return result


# ---------------------------------------------------------------------------
# plot
# ---------------------------------------------------------------------------

COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22"]


def _errbar_style(df, plan):
    """返回误差线类型与计算列。"""
    return plan.get("error_bar", "sd")  # sd | sem | ci95 | none


def _sig_stars(p):
    """把 p 值映射为显著性星号（ns / * / ** / ***）。"""
    if p is None:
        return ""
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


def _annotate_bar_significance(ax, df, x, y, alpha=0.05):
    """无 group 的柱状图：组数 2–4 时自动做两两/事后比较并在柱上方标注显著性。

    返回 (caption片段, 显著性明细列表)；检验全部复用 compare_two/compare_multi，
    与 stats 口径一致，不另写一套计算。
    """
    cats = df[x].astype(str).unique()
    if not (2 <= len(cats) <= 4) or not pd.api.types.is_numeric_dtype(df[y]):
        return None, []
    groups = {c: df.loc[df[x].astype(str) == c, y].dropna().values for c in cats}
    if any(len(v) < 2 for v in groups.values()):
        return None, []
    means = [np.mean(groups[c]) for c in cats]
    ymax = max(means)
    top, bottom = ax.get_ylim()
    yspan = (top - bottom) if top > bottom else max(1.0, ymax)
    details = []
    if len(cats) == 2:
        r = compare_two(groups[cats[0]], groups[cats[1]], alpha=alpha)
        p = r.get("p")
        stars = _sig_stars(p)
        ybar = ymax + 0.10 * yspan
        ax.plot([0, 0, 1, 1], [ybar, ybar + 0.03 * yspan, ybar + 0.03 * yspan, ybar], lw=1.0, color="black")
        ax.text(0.5, ybar + 0.05 * yspan, stars, ha="center", va="bottom", fontsize=10)
        details.append({"comparison": f"{cats[0]} vs {cats[1]}", "method": r.get("method"), "p": p, "significance": stars})
    else:
        r = compare_multi({c: groups[c] for c in cats}, alpha=alpha)
        ref = cats[0]
        for j, c in enumerate(cats[1:], start=1):
            pr = compare_two(groups[ref], groups[c], alpha=alpha)
            p = pr.get("p")
            stars = _sig_stars(p)
            ybar = max(means[0], means[j]) + 0.10 * yspan + 0.16 * yspan * (j - 1)
            ax.plot([0, 0, j, j], [ybar, ybar + 0.03 * yspan, ybar + 0.03 * yspan, ybar], lw=1.0, color="black")
            ax.text(j / 2, ybar + 0.05 * yspan, stars, ha="center", va="bottom", fontsize=10)
            details.append({"comparison": f"{ref} vs {c}", "method": pr.get("method"), "p": p, "significance": stars})
    ax.set_ylim(top=ymax + 0.55 * yspan)
    cap = "significance: " + "; ".join(f"{d['comparison']} {d['significance']}" for d in details)
    return cap, details


def plot(path, plan, outdir):
    df, meta = load_dataframe(path)
    os.makedirs(outdir, exist_ok=True)
    if not isinstance(plan, dict):
        return {"kind": None, "error": f"绘图计划不是对象（{str(plan)[:40]}）", "caption": None}
    plan = plan or {}
    kind = plan.get("kind", "auto")
    x = plan.get("x")
    y = plan.get("y")
    group = plan.get("group")
    logy = bool(plan.get("log_y", False))
    logx = bool(plan.get("log_x", False))
    err = plan.get("error_bar", "none")

    # 自动选图
    if kind == "auto":
        if x is None and y is None:
            raise ValueError("plot 需要指定 x/y 或 kind")
        y_is_num = y is None or pd.api.types.is_numeric_dtype(df[y])
        x_cat = x is not None and (pd.api.types.is_object_dtype(df[x]) or pd.api.types.is_categorical_dtype(df[x]) or df[x].nunique() < 10)
        y_cat = y is not None and not y_is_num
        if y is not None and not y_is_num:
            kind = "count"  # 分类 y 只能计数，不可均值/箱线/散点
        elif group:
            kind = "bar" if x_cat else "line"
        elif x is not None and y is not None:
            kind = "bar" if (x_cat and not y_cat) else ("scatter" if (not x_cat and not y_cat) else "box")
        else:
            kind = "hist" if y else "count"

    # 列存在性校验：缺列返回明确错误而不是 KeyError 崩溃
    for col in (x, y, group):
        if col is not None and col not in df.columns:
            return {"kind": kind, "error": f"列不存在: {col}（可用列: {list(df.columns)}）", "caption": None}
    # 缺 y 的 bar/line/scatter 退化为 x 计数，不崩溃
    if y is None and kind in ("bar", "line", "scatter"):
        kind = "count"

    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    caption_parts = []

    if kind == "bar":
        sub = df[[x, y, group]].dropna() if group else df[[x, y]].dropna()
        if group:
            piv = sub.pivot_table(index=x, columns=group, values=y, aggfunc="mean")
            # 分组柱也要误差线（sd/sem/ci95），按 (x, group) 组合逐格计算
            yerr = None
            if err != "none":
                g = sub.groupby([x, group])[y]
                if err == "sd":
                    ev = g.std(ddof=1)
                elif err == "sem":
                    ev = g.sem()
                elif err == "ci95":
                    cnt = g.count()
                    ev = sps.t.ppf(0.975, (cnt - 1).clip(lower=1)) * g.sem()
                else:
                    ev = None
                if ev is not None:
                    yerr = ev.unstack().reindex(index=piv.index, columns=piv.columns)
            piv.plot(kind="bar", ax=ax, yerr=yerr, capsize=3, color=COLORS[:len(piv.columns)])
            eb = f"±{err.upper()}" if err not in ("none", None) else ""
            caption_parts.append(f"mean{eb} {y} by {x} grouped by {group}")
        else:
            agg = sub.groupby(x)[y].agg(["mean", "std", "sem", "count"])
            if err == "sd":
                yerr = agg["std"]
            elif err == "sem":
                yerr = agg["sem"]
            elif err == "ci95":
                df_ = (agg["count"] - 1).clip(lower=1)
                yerr = sps.t.ppf(0.975, df_) * agg["sem"]
            else:
                yerr = None
            agg["mean"].plot(kind="bar", ax=ax, yerr=yerr, capsize=3, color=COLORS[0])
            caption_parts.append(f"bar: mean±{err.upper() if err != 'none' else 'no error'} {y} by {x}, n per group from data")
            # 显著性标注：无 group 的柱状图、组数 2–4、y 数值时自动标注（sig_annotate:false 关闭）
            if plan.get("sig_annotate", True):
                sig_cap, _ = _annotate_bar_significance(ax, sub, x, y)
                if sig_cap:
                    caption_parts.append(sig_cap)
        ax.set_ylabel(str(y))
    elif kind == "scatter":
        sub = df[[x, y, group]].dropna() if group else df[[x, y]].dropna()
        if group:
            for i, g in enumerate(sub[group].unique()):
                gg = sub[sub[group] == g]
                ax.scatter(gg[x], gg[y], label=str(g), color=COLORS[i % len(COLORS)], s=20)
            ax.legend()
            caption_parts.append(f"scatter {y} vs {x} by {group}")
        else:
            ax.scatter(sub[x], sub[y], color=COLORS[0], s=20)
            caption_parts.append(f"scatter {y} vs {x}, n={len(sub)}")
    elif kind == "box":
        if y is not None and not pd.api.types.is_numeric_dtype(df[y]):
            return {"kind": kind, "error": f"box 需要数值列 y（{y} 为非数值），请改 kind=count 或指定数值列", "caption": None}
        if group:
            cats = df[group].dropna().unique()
            data = [df.loc[df[group] == c, y].dropna() for c in cats]
            ax.boxplot(data, tick_labels=[str(c) for c in cats])
            caption_parts.append(f"boxplot {y} by {group}")
        else:
            ax.boxplot(df[y].dropna())
            caption_parts.append(f"boxplot {y}")
    elif kind == "line":
        sub = df[[x, y]].dropna().sort_values(x)
        ax.plot(sub[x], sub[y], color=COLORS[0])
        caption_parts.append(f"line {y} vs {x}")
    elif kind == "hist":
        ax.hist(df[y].dropna(), bins=plan.get("bins", 20), color=COLORS[0], edgecolor="white")
        caption_parts.append(f"histogram of {y}")
    elif kind == "count":
        # 分类变量计数图：x 的各类计数（可按 y/group 分组），不依赖数值 y
        if x is None:
            raise ValueError("count 需要指定 x")
        other = group if group else (y if y is not None else None)
        if other is not None:
            ct = pd.crosstab(df[x].astype(str), df[other].astype(str))
            ct.plot(kind="bar", ax=ax, color=COLORS[:max(1, len(ct.columns))])
            caption_parts.append(f"count of {x} by {other}")
        else:
            cnt = df[x].astype(str).value_counts()
            ax.bar([str(c) for c in cnt.index], cnt.values, color=COLORS[0])
            caption_parts.append(f"count of {x}")
    else:
        raise ValueError(f"unsupported kind: {kind}")

    if logy:
        ax.set_yscale("log")
        caption_parts.append("y-axis log scale")
    if logx:
        ax.set_xscale("log")
        caption_parts.append("x-axis log scale")
    ax.set_xlabel(str(x) if x else "")
    ax.set_ylabel(str(y) if y else "")
    ax.set_title(plan.get("title", ""))
    ax.grid(True, alpha=0.3)
    fig.tight_layout()

    svg = os.path.join(outdir, "figure.svg")
    png = os.path.join(outdir, "figure.png")
    pdf = os.path.join(outdir, "figure.pdf")
    fig.savefig(svg, format="svg")
    fig.savefig(png, dpi=300)
    try:
        fig.savefig(pdf, format="pdf")
    except Exception:
        pdf = None
    plt.close(fig)

    n = int(df.dropna().shape[0])
    caption = "; ".join(caption_parts) + f"; n={n}"
    with open(os.path.join(outdir, "caption.txt"), "w", encoding="utf-8") as f:
        f.write(caption + "\n")
    return {"kind": kind, "caption": caption, "svg": svg, "png": png, "pdf": pdf, "cjk_font": _CJK_FONT}


# ---------------------------------------------------------------------------
# pipeline（D4 多步骤编排）
# ---------------------------------------------------------------------------

def pipeline(data_path, config, outdir):
    """导入→清洗→统计→出图→报告 串行执行，保存每步中间产物与统一报告。"""
    os.makedirs(outdir, exist_ok=True)
    if not isinstance(config, dict):
        config = {}
        plan_note = "编排配置不是对象，已忽略"
    else:
        plan_note = None
    result = {"input": os.path.abspath(data_path), "steps": []}
    if plan_note:
        result["note"] = plan_note

    info, _ = inspect(data_path)
    result["inspect"] = info
    result["steps"].append("inspect")

    data_for_next = data_path
    if config.get("clean_rules"):
        try:
            clean_out = os.path.join(outdir, "clean")
            cleaned_csv, clean_report = clean(data_path, config["clean_rules"], clean_out)
            result["clean_report"] = clean_report
            result["cleaned_csv"] = cleaned_csv
            result["steps"].append("clean")
            data_for_next = cleaned_csv
        except Exception as e:
            result["clean_report"] = {"error": f"{type(e).__name__}: {e}"}
            result["steps"].append("clean_error")

    if config.get("stats_plan"):
        try:
            stats_out = os.path.join(outdir, "stats")
            result["stats"] = stats(data_for_next, config["stats_plan"], stats_out)
            result["steps"].append("stats")
        except Exception as e:
            result["stats"] = {"error": f"{type(e).__name__}: {e}"}
            result["steps"].append("stats_error")

    if config.get("plot_plan"):
        try:
            plot_out = os.path.join(outdir, "plot")
            result["plot"] = plot(data_for_next, config["plot_plan"], plot_out)
            result["steps"].append("plot")
        except Exception as e:
            result["plot"] = {"error": f"{type(e).__name__}: {e}"}
            result["steps"].append("plot_error")

    result["outputs_dir"] = os.path.abspath(outdir)
    with open(os.path.join(outdir, "pipeline_report.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=_json_safe)
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _load_json_file(p):
    """规则/计划/配置：优先按文件路径读；否则若为内联 JSON 则解析；路径不存在则报错，不静默跑空规则。"""
    if not p:
        return {}
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    s = str(p).strip()
    if s[:1] in ("{", "["):
        try:
            return json.loads(s)
        except Exception:
            pass
    raise FileNotFoundError(f"规则/计划/配置文件不存在，也不是内联 JSON: {str(p)[:100]}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="科研数据分析共享底座")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("inspect"); p.add_argument("path")
    p = sub.add_parser("clean"); p.add_argument("path"); p.add_argument("rules", nargs="?"); p.add_argument("outdir")
    p = sub.add_parser("stats"); p.add_argument("path"); p.add_argument("plan", nargs="?"); p.add_argument("outdir")
    p = sub.add_parser("plot"); p.add_argument("path"); p.add_argument("plan", nargs="?"); p.add_argument("outdir")
    p = sub.add_parser("pipeline"); p.add_argument("path"); p.add_argument("config", nargs="?"); p.add_argument("outdir")
    ap.add_argument("--self-test", action="store_true")

    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.cmd == "inspect":
        info, _ = inspect(args.path)
        print(json.dumps(info, ensure_ascii=False, indent=2, default=_json_safe))
        return 0
    if args.cmd == "clean":
        rules = _load_json_file(args.rules)
        out, report = clean(args.path, rules, args.outdir)
        print(json.dumps(report, ensure_ascii=False, indent=2, default=_json_safe))
        return 0
    if args.cmd == "stats":
        plan = _load_json_file(args.plan)
        res = stats(args.path, plan, args.outdir)
        print(json.dumps(res, ensure_ascii=False, indent=2, default=_json_safe))
        return 0
    if args.cmd == "plot":
        plan = _load_json_file(args.plan)
        res = plot(args.path, plan, args.outdir)
        print(json.dumps(res, ensure_ascii=False, indent=2, default=_json_safe))
        return 0
    if args.cmd == "pipeline":
        config = _load_json_file(args.config)
        res = pipeline(args.path, config, args.outdir)
        print(json.dumps(res, ensure_ascii=False, indent=2, default=_json_safe))
        return 0
    ap.print_help()
    return 1


def self_test():
    import tempfile
    d = tempfile.mkdtemp(prefix="scidata_")
    # 造一个带缺失/异常/重复/分组的数据集
    np.random.seed(0)
    n = 60
    g = ["A"] * 30 + ["B"] * 30
    v = list(np.random.normal(10, 2, 30)) + list(np.random.normal(12, 2, 30))
    v[0] = np.nan
    v[1] = 999.0
    df = pd.DataFrame({"group": g, "value": v})
    # 加一行完全重复
    df = pd.concat([df, df.iloc[[2]]], ignore_index=True)
    csv = os.path.join(d, "data.csv")
    df.to_csv(csv, index=False)

    info, _ = inspect(csv)
    assert info["shape"][0] == 61

    rules = {"sentinel_columns": ["value"], "outlier": {"method": "iqr", "action": "winsorize", "columns": ["value"]}, "deduplicate": {}}
    outdir = os.path.join(d, "clean")
    _, rep = clean(csv, rules, outdir)
    assert os.path.exists(os.path.join(outdir, "cleaned.csv"))

    plan = {"describe_columns": ["value"], "compare": {"column": "value", "group_column": "group"}}
    res = stats(csv, plan, os.path.join(d, "stats"))
    assert "comparison" in res and res["comparison"]["method"] in ("independent_t_test", "welch_t_test", "mann_whitney_u")

    pplan = {"kind": "box", "y": "value", "group": "group", "error_bar": "sd"}
    pr = plot(csv, pplan, os.path.join(d, "plot"))
    assert os.path.exists(pr["svg"]) and os.path.exists(pr["png"]) and os.path.exists(os.path.join(d, "plot", "caption.txt"))

    # —— 红蓝对抗回归：zscore+winsorize 必须缩尾，不能置 NaN ——
    zdf = pd.DataFrame({"v": [10.0] * 18 + [50.0, 60.0]})
    zcsv = os.path.join(d, "zscore.csv")
    zdf.to_csv(zcsv, index=False)
    _, zrep = clean(zcsv, {"outlier": {"method": "zscore", "action": "winsorize", "columns": ["v"], "k": 2.5}},
                    os.path.join(d, "zclean"))
    zout = pd.read_csv(os.path.join(d, "zclean", "cleaned.csv"))
    assert zout["v"].isna().sum() == 0, "zscore+winsorize 不应产生 NaN"
    assert zout["v"].max() < 50.0, "异常值 50/60 应被缩尾到上限以内"

    # —— 红蓝对抗回归：空表/空文件不崩溃 ——
    empty_csv = os.path.join(d, "empty.csv")
    open(empty_csv, "w").write("")
    _, erep = clean(empty_csv, {}, os.path.join(d, "eclean"))
    assert os.path.exists(os.path.join(d, "eclean", "cleaned.csv"))

    # —— 红蓝对抗回归：含 'trace' 等非数值标签不静默丢，且如实 flag ——
    mdf = pd.DataFrame({"v": ["1.5", "2.3", "NA", "trace", "4.0"]})
    mcsv = os.path.join(d, "mixed.csv")
    mdf.to_csv(mcsv, index=False)
    _, mrep = clean(mcsv, {}, os.path.join(d, "mclean"))
    acts = [a["action"] for a in mrep["actions"]]
    assert "flag_non_numeric" in acts, "含非数值标签应 flag，而非静默丢"

    # —— 红蓝对抗回归：常量组差异检验必须报错，不能跑 t 检验 ——
    cres = compare_two([5, 5, 5, 5, 5, 5], [1, 2, 3, 4, 5, 6])
    assert cres.get("error") and cres.get("method") is None, "常量组应报未定义，不能出 t 检验 p 值"

    # —— 红蓝对抗回归：分类 y 的 auto 选图不得崩溃（应退化为 count）——
    cdf = pd.DataFrame({"xcat": ["A", "B", "C"] * 4, "ycat": ["p", "q", "r", "s"] * 3})
    ccsv = os.path.join(d, "catcat.csv")
    cdf.to_csv(ccsv, index=False)
    cres2 = plot(ccsv, {"kind": "auto", "x": "xcat", "y": "ycat"}, os.path.join(d, "cc"))
    assert cres2.get("kind") == "count" and not cres2.get("error"), "分类 y 的 auto 图应退化为 count 不崩溃"

    # —— 红蓝对抗回归：convert 含非数值标签不整体 coerce、dedup 引用删列不崩溃 ——
    m2 = pd.DataFrame({"m": ["1.5", "2.0", "trace", "3.0"]})
    m2.to_csv(os.path.join(d, "m2.csv"), index=False)
    _, m2rep = clean(os.path.join(d, "m2.csv"), {"convert": {"m": {"factor": 1000.0}}}, os.path.join(d, "m2o"))
    assert any(a["action"] == "convert_skipped" for a in m2rep["actions"]), "含非数值标签的单位转换应跳过并记录"
    ddf = pd.DataFrame({"id": [1, 1, 2, 3], "v": [1, 2, 3, 4], "bad": [None, 1, 2, 3]})
    ddf.to_csv(os.path.join(d, "dd.csv"), index=False)
    _, ddrep = clean(os.path.join(d, "dd.csv"),
                     {"missing": {"drop_columns_if_missing_above": 0.0}, "deduplicate": {"keys": ["bad"]}},
                     os.path.join(d, "ddo"))
    assert any(a["action"] == "dedup_skipped" for a in ddrep["actions"]), "dedup 引用删列应跳过不崩溃"

    # —— 红蓝对抗回归：显式 box + 非数值 y 必须返回明确错误不崩溃 ——
    bres = plot(ccsv, {"kind": "box", "x": "xcat", "y": "ycat"}, os.path.join(d, "boxc"))
    assert bres.get("error") and bres.get("kind") == "box", "显式 box 分类 y 应返回明确错误"

    # —— 红蓝对抗回归：describe_columns 引用缺失列要如实报告 ——
    sres = stats(ccsv, {"describe_columns": ["不存在列", "xcat"]}, os.path.join(d, "sm"))
    assert sres.get("descriptive_missing_columns") == ["不存在列"], "describe 缺失列应如实列出"

    # —— 红蓝对抗回归：Welch 自由度用 Welch–Satterthwaite，不是 n1+n2-2 ——
    np.random.seed(11)
    wa = np.random.normal(10, 2, 30); wb = np.random.normal(12, 8, 30)
    wr = compare_two(wa, wb)
    import scipy.stats as _st
    assert wr.get("method") == "welch_t_test" and abs(float(wr["df"]) - float(_st.ttest_ind(wa, wb, equal_var=False).df)) < 0.5, \
        "Welch 自由度应等于 Welch–Satterthwaite"

    # —— 红蓝对抗回归：配对检验 CI 用配对差值 SE ——
    np.random.seed(12)
    px = np.random.normal(10, 2, 20); py = px + np.random.normal(1, 1, 20)
    pr = compare_two(px, py, paired=True)
    pdiff = px - py
    pse = pdiff.std(ddof=1) / np.sqrt(len(pdiff))
    ptc = _st.t.ppf(0.975, len(pdiff) - 1)
    p_lo, p_hi = pdiff.mean() - ptc * pse, pdiff.mean() + ptc * pse
    assert abs(float(pr["ci_mean_diff"]["ci_low"]) - p_lo) < 1e-4 and abs(float(pr["ci_mean_diff"]["ci_high"]) - p_hi) < 1e-4, \
        "配对检验 CI 应用配对差值标准差"

    # —— 红蓝对抗回归：eta_squared / cramers_v 有效数字口径一致 ——
    np.random.seed(13)
    mr = compare_multi({"A": np.random.normal(10, 2, 20), "B": np.random.normal(12, 2, 20), "C": np.random.normal(15, 2, 20)})
    es = mr.get("eta_squared")
    assert es is None or len(str(es).split(".")[-1]) <= 6, f"eta_squared 有效数字应≤6位，实际 {es}"

    # —— 红蓝对抗回归：bar 图 2 组自动显著性标注，sig_annotate:false 可关闭 ——
    np.random.seed(14)
    sgdf = pd.DataFrame({"g": ["Ctrl"] * 15 + ["Drug"] * 15,
                         "v": list(np.random.normal(10, 2, 15)) + list(np.random.normal(14, 2, 15))})
    sgcsv = os.path.join(d, "sig.csv")
    sgdf.to_csv(sgcsv, index=False)
    sgr = plot(sgcsv, {"kind": "bar", "x": "g", "y": "v"}, os.path.join(d, "sgo"))
    sgcap = open(os.path.join(d, "sgo", "caption.txt"), encoding="utf-8").read()
    assert "significance:" in sgcap, "2 组 bar 应自动标显著性"
    sgr2 = plot(sgcsv, {"kind": "bar", "x": "g", "y": "v", "sig_annotate": False}, os.path.join(d, "sgoff"))
    sgcap2 = open(os.path.join(d, "sgoff", "caption.txt"), encoding="utf-8").read()
    assert "significance:" not in sgcap2, "sig_annotate:false 应关闭显著性标注"

    print("SELF_TEST PASS")
    print(json.dumps(res["comparison"], ensure_ascii=False, indent=2, default=_json_safe))
    return 0


if __name__ == "__main__":
    sys.exit(main())
