#!/usr/bin/env python3
"""protect_verify.py — verify that numbers, units, formulas, citation markers
and figure/table/equation numbers are preserved in a literature translation
(red-candidate).

For every source paragraph the script deterministically extracts:
  * numbers (integer / thousands / decimal / scientific notation)
  * quantities = number immediately followed by a unit (%, °C, nm, mol/L, ...)
  * numeric citations [1], [1,2], [3-5]
  * author-year citation years (Name et al., 2019)
  * LaTeX \\cite{...}
  * inline/display formula spans ($...$, \\(...\\), \\[...\\], $$...$$)
  * equation references (Eq. (3)) and figure/table numbers (Figure 1, Table 2)

Each token must appear in the translation (full/half-width and whitespace
normalized), or the paragraph must be flagged uncertain. Outputs a JSON report
with protected_token_rate and per-paragraph/per-kind statistics.

Exit code: 0 = rate >= --min-rate, 1 = dropped tokens found, 2 = input error.
"""
import argparse
import json
import re
import sys

NUM_RE = re.compile(
    r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?")
UNIT_AT = re.compile(
    r"\s*(?:%|‰|°C|°F|℃|℉|nm|µm|μm|mm|cm|dm|km|m|kg|g|mg|μg|µg|s|ms|min|"
    r"h|hr|Hz|kHz|MHz|GHz|eV|keV|MeV|GeV|K|Pa|kPa|MPa|GPa|mol|mM|μM|µM|nM|"
    r"mL|µL|μL|V|mV|kV|A|mA|W|kW|MW|J|kJ|N|kN|Da|kDa|bp|kb|Mb|rpm|"
    r"dB|ppm|ppb|ppt|kcal|cal|"
    r"(?:g|mg|mol|m)/(?:L|s|h)|M)(?![A-Za-z0-9])")
CITE_NUM_RE = re.compile(r"\[[0-9]+(?:\s*[,\-–]\s*[0-9]+)*\]")
CITE_YEAR_RE = re.compile(
    r"\b[A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\-]+))?\s*,"
    r"\s*((?:19|20)\d{2}[a-z]?)")
CITE_LATEX_RE = re.compile(r"\\cite\{[^}]+\}")
FORMULA_RE = re.compile(
    r"\$\$.*?\$\$|\$[^$\n]+\$|\\\(.*?\\\)|\\\[.*?\\\]")
EQREF_NUM_RE = re.compile(r"(?:Eq\.?|Equation)\s*\(?(\d+)\)?")
FIGTAB_RE = re.compile(r"\b(?:Fig\.?|Figure|Table)\s*\d+[a-z]?")

_FW = {
    "０": "0", "１": "1", "２": "2", "３": "3", "４": "4",
    "５": "5", "６": "6", "７": "7", "８": "8", "９": "9",
    "，": ",", "．": ".", "（": "(", "）": ")", "［": "[", "］": "]",
    "％": "%", "－": "-", "＋": "+", "＝": "=", "　": " ",
    "µ": "μ", "℃": "°c", "℉": "°f",
}


def _compact(s):
    out = []
    for ch in str(s):
        out.append(_FW.get(ch, ch))
    s = "".join(out).lower()
    return re.sub(r"\s+", "", s)


def _tokens(text):
    toks = []
    for m in NUM_RE.finditer(text):
        num = m.group(0)
        um = UNIT_AT.match(text, m.end())
        if um:
            toks.append(("quantity", num + um.group(0)))
        else:
            toks.append(("number", num))
    for m in CITE_NUM_RE.finditer(text):
        toks.append(("citation_num", m.group(0)))
    for m in CITE_YEAR_RE.finditer(text):
        toks.append(("citation_year", m.group(1)))
    for m in CITE_LATEX_RE.finditer(text):
        toks.append(("latex_cite", m.group(0)))
    for m in FORMULA_RE.finditer(text):
        toks.append(("formula", m.group(0)))
    for m in EQREF_NUM_RE.finditer(text):
        toks.append(("eqref", m.group(1)))
    for m in FIGTAB_RE.finditer(text):
        toks.append(("figtab", m.group(0)))
    return toks


def _present(kind, token, target):
    tc = _compact(target)
    if kind in ("figtab", "eqref"):
        return any(_compact(n) in tc for n in re.findall(r"\d+[a-z]?", token))
    return _compact(token) in tc


def protect(result):
    trans = result.get("translation") or {}
    paras = trans.get("paragraphs") or []
    paras = [p for p in paras if isinstance(p, dict)]

    report = {
        "protected_token_rate": 1.0,
        "total_tokens": 0, "preserved": 0, "flagged": 0, "dropped": 0,
        "by_kind": {}, "paragraphs": [], "dropped_tokens": [],
    }
    kinds = {}
    for p in paras:
        src = p.get("source") or ""
        tgt = p.get("target") or ""
        uncertain = bool(p.get("uncertain")) or bool(
            p.get("uncertainty_note"))
        pt = {"id": p.get("id"), "total": 0, "preserved": 0, "dropped": 0}
        if not src:
            report["paragraphs"].append(pt)
            continue
        for kind, tok in _tokens(src):
            report["total_tokens"] += 1
            pt["total"] += 1
            k = kinds.setdefault(kind, {"total": 0, "preserved": 0,
                                        "dropped": 0})
            k["total"] += 1
            if _present(kind, tok, tgt):
                report["preserved"] += 1
                pt["preserved"] += 1
                k["preserved"] += 1
            elif uncertain:
                report["flagged"] += 1
            else:
                report["dropped"] += 1
                pt["dropped"] += 1
                k["dropped"] += 1
                report["dropped_tokens"].append({
                    "paragraph": p.get("id"), "kind": kind, "token": tok,
                    "reason": "not found in translation",
                })
        report["paragraphs"].append(pt)
    report["by_kind"] = kinds
    total = report["total_tokens"]
    report["protected_token_rate"] = (
        (total - report["dropped"]) / total if total else 1.0)
    return report


def main(argv):
    ap = argparse.ArgumentParser(
        description="Verify numbers/units/formulas/citations are preserved in "
                    "a translation result.json.")
    ap.add_argument("result_json", nargs="?", default="-",
                    help="path to result.json, or '-' for stdin (default: -)")
    ap.add_argument("--min-rate", type=float, default=0.95,
                    help="minimum protected_token_rate to pass (default 0.95; "
                         "允许少量合法改写/变体，低于阈值才判失败)")
    ap.add_argument("--report", default=None,
                    help="write JSON report to this file (default: stdout)")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        if args.result_json == "-":
            raw = sys.stdin.read()
        else:
            with open(args.result_json, "r", encoding="utf-8") as fh:
                raw = fh.read()
        result = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    report = protect(result)
    out = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(out + "\n")
        print("report written: %s" % args.report)
    else:
        print(out)

    if report["protected_token_rate"] < args.min_rate:
        print("FAIL: protected_token_rate=%.3f dropped=%d"
              % (report["protected_token_rate"], report["dropped"]),
              file=sys.stderr)
        return 1
    print("PASS: protected_token_rate=%.3f" % report["protected_token_rate"],
          file=sys.stderr)
    return 0


def _self_test():
    good = {
        "case_id": "case-x", "status": "partial",
        "translation": {"paragraphs": [
            {"id": "p-1",
             "source": "The rate is 250 nm at 98.6 °C (Smith et al., 2019), "
                       "see Eq. (3) and Figure 1; $E=mc^2$.",
             "target": "速率为 250 nm，温度 98.6 ℃（Smith 等，2019），见式（3）"
                       "与图 1；$E=mc^2$。",
             "source_location": {"page": 1}},
        ]},
        "glossary": [], "sources": [], "uncertainty": [],
        "change_records": [],
    }
    rep = protect(good)
    assert rep["protected_token_rate"] == 1.0, rep["dropped_tokens"]

    bad = {
        "case_id": "case-x", "status": "partial",
        "translation": {"paragraphs": [
            {"id": "p-1", "source": "The rate is 250 nm.",
             "target": "速率很快。", "source_location": {"page": 1}},
        ]},
        "glossary": [], "sources": [], "uncertainty": [],
        "change_records": [],
    }
    rep = protect(bad)
    assert rep["dropped"] >= 1 and rep["protected_token_rate"] < 1.0, rep

    print("self-test PASS: protect_verify.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
