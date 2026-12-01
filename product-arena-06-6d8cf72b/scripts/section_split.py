#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic section splitter for a paper's plain-text layer.

Reads a UTF-8 text file (the paper text the Agent already extracted from the
PDF/JATS) and returns a list of sections in the order they appear, each with a
start/end line range, a heading, a level and a *role guess*. The role guess is a
heuristic seed only: the Agent MUST confirm it against the paper and use it to
build the final `structure` array in result.json. This is the "对得上" helper —
it prevents the Agent from falling back to a generic summary template.

Detection strategies (in order):
  1. Markdown/ATX headings:  "#", "##", ... at line start.
  2. Numbered headings: "1. Introduction", "1.1 Data", "2.3 方法", "3：结论".
  3. Unnumbered keyword headings (EN/zh) as standalone short lines.
  4. ALL-CAPS short lines (English section titles without numbering).

Known limitations (documented, not hidden): inline headings on the same line as
body text are not split; a numbered sentence may occasionally be mis-detected
when it is short and title-like. Treat the output as a candidate list, always
verify against the original pages before finalizing.

Python 3 standard library only.
Exit codes: 0 = success, 2 = input error.
"""
import argparse
import json
import re
import sys
import unicodedata

# ---------------------------------------------------------------- heuristics
ATX_RE = re.compile(r"^\s*(#{1,6})\s+(.{1,120})$")
# Explicit-punctuation numbered heading ("1. Introduction", "2.3 方法", "3：结论").
# Title must not start with a digit, which disambiguates "3.1 Data" (number 3.1)
# from "3. Introduction" (number 3, dot separator).
NUMBERED_RE = re.compile(
    r"^\s*(\d{1,2}(?:[.\u3002]\d{1,2}){0,3})\s*[.\u3002\u3001:：\-–—]\s*([^\d].{0,119})$"
)
# Bare-number heading ("2.3 Data", "3 Methods"): title must start uppercase/CJK.
NUMBERED_SPACE_RE = re.compile(
    r"^\s*(\d{1,2}(?:[.\u3002]\d{1,2}){0,3})\s+([^\d].{0,110})$"
)
ALLCAPS_RE = re.compile(r"^\s*[A-Z][A-Z0-9 &/,'\u2019-]{2,80}\s*$")

# ordered keyword -> role (English first, longer phrases first)
KEYWORD_ROLES = [
    ("materials and methods", "method"),
    ("experimental setup", "method"),
    ("study design", "method"),
    ("data and methods", "method"),
    ("experimental results", "results"),
    ("results and discussion", "discussion"),
    ("discussion and conclusion", "conclusion"),
    ("concluding remarks", "conclusion"),
    ("related work", "background"),
    ("limitations and future work", "limitation"),
    ("supplementary material", "appendix"),
    ("acknowledgments", "other"),
    ("acknowledgements", "other"),
    ("abstract", "abstract"),
    ("introduction", "introduction"),
    ("background", "background"),
    ("methodology", "method"),
    ("methods", "method"),
    ("method", "method"),
    ("model", "method"),
    ("data", "data"),
    ("experiments", "method"),
    ("experiment", "method"),
    ("results", "results"),
    ("findings", "results"),
    ("discussion", "discussion"),
    ("conclusion", "conclusion"),
    ("conclusions", "conclusion"),
    ("summary", "conclusion"),
    ("limitations", "limitation"),
    ("limitation", "limitation"),
    ("references", "reference"),
    ("bibliography", "reference"),
    ("appendix", "appendix"),
    ("supplement", "appendix"),
    # Chinese keywords
    ("材料与方法", "method"),
    ("数据与方法", "method"),
    ("实验方法", "method"),
    ("研究设计", "method"),
    ("研究方法", "method"),
    ("实验结果", "results"),
    ("研究发现", "results"),
    ("结果与讨论", "discussion"),
    ("讨论与结论", "conclusion"),
    ("研究局限", "limitation"),
    ("局限性", "limitation"),
    ("局限与展望", "limitation"),
    ("补充材料", "appendix"),
    ("参考文献", "reference"),
    ("摘要", "abstract"),
    ("引言", "introduction"),
    ("绪论", "introduction"),
    ("前言", "introduction"),
    ("背景", "background"),
    ("方法", "method"),
    ("模型", "method"),
    ("数据", "data"),
    ("结果", "results"),
    ("讨论", "discussion"),
    ("结论", "conclusion"),
    ("小结", "conclusion"),
    ("总结", "conclusion"),
    ("局限", "limitation"),
    ("不足", "limitation"),
    ("附录", "appendix"),
    ("致谢", "other"),
]


def _norm_title(s):
    s = unicodedata.normalize("NFKC", str(s))
    s = s.strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .:：-–—")


def role_from_title(title):
    t = _norm_title(title)
    if not t:
        return None, "none"
    for kw, role in KEYWORD_ROLES:
        kw = kw.lower()
        if t == kw or t.startswith(kw + " ") or t.startswith(kw + ":"):
            return role, "keyword"
    return None, "none"


def _title_like(title):
    """Reduce numbered-sentence false positives: short, or starts uppercase/CJK."""
    if not title:
        return False
    words = title.split()
    if len(words) > 20:
        return False
    first = title[0]
    if first.isdigit() or ("A" <= first <= "Z"):
        return True
    if "\u4e00" <= first <= "\u9fff":
        return True
    # short lowercase phrase is acceptable (e.g. "data and methods")
    return len(words) <= 6


def _strong_title(title):
    """For bare-number headings: first char must be uppercase ASCII or CJK."""
    if not title:
        return False
    first = title[0]
    if "A" <= first <= "Z":
        return len(title.split()) <= 20
    if "\u4e00" <= first <= "\u9fff":
        return True
    return False


def classify_heading(line):
    """Return (level, heading, role_guess, matched_by) or None."""
    raw = line.rstrip("\n")
    if not raw.strip():
        return None
    text = raw.strip()

    m = ATX_RE.match(raw)
    if m:
        level = len(m.group(1))
        title = m.group(2).strip()
        role, conf = role_from_title(title)
        return level, title, role, "atx"

    m = NUMBERED_RE.match(raw)
    if m:
        num, title = m.group(1), m.group(2).strip()
        if _title_like(title):
            level = num.count(".") + num.count("\u3002") + 1
            role, conf = role_from_title(title)
            return level, title, role, "numbered"

    m = NUMBERED_SPACE_RE.match(raw)
    if m:
        num, title = m.group(1), m.group(2).strip()
        if _strong_title(title):
            level = num.count(".") + num.count("\u3002") + 1
            role, conf = role_from_title(title)
            return level, title, role, "numbered"

    # unnumbered keyword heading: short, standalone, no trailing sentence punctuation
    if len(text) <= 80 and not re.search(r"[.!?。！？]$", text):
        role, conf = role_from_title(text)
        if conf == "keyword":
            words = text.split()
            if len(words) <= 12:
                return 1, text, role, "keyword"

    if ALLCAPS_RE.match(raw):
        role, conf = role_from_title(text)
        return 1, text, role, "allcaps"

    return None


def split_text(text):
    lines = text.split("\n")
    sections = []
    i = 0
    n = len(lines)
    while i < n:
        hit = classify_heading(lines[i])
        if hit:
            level, heading, role, matched_by = hit
            # first ATX heading of a single-paper text is almost always the title
            if len(sections) == 0 and matched_by == "atx" and role is None:
                role = "title"
            start = i + 1  # 1-based
            j = i + 1
            while j < n and classify_heading(lines[j]) is None:
                j += 1
            end = j  # inclusive line index of the last body line (1-based)
            sections.append({
                "section_id": "sec-%d" % (len(sections) + 1),
                "heading": heading,
                "level": level,
                "role_guess": role,
                "role_guess_confidence": "keyword" if role else "format" if matched_by in ("allcaps", "atx") else "none",
                "matched_by": matched_by,
                "start_line": start,
                "end_line": end,
            })
            i = j
        else:
            i += 1
    return {"total_lines": n, "sections": sections}


# ---------------------------------------------------------------- self-test
SELF_TEXT = """\
# Synthetic Paper Title

Abstract

We study X. This is the abstract body.

1. Introduction

X is important. We ask whether X affects Y.

2. Materials and Methods

We collected n=120 records. We fit a regression.

3.1 Data

The data are synthetic.

3.2 Model

We use ordinary least squares.

3. Results

X raises Y by 3%.

4. Discussion

The result holds only when X is stationary.

5. Conclusion

X matters for Y.

References

[1] A. Author.
"""


def self_test():
    ok = True
    res = split_text(SELF_TEXT)
    heads = [(s["heading"], s["role_guess"]) for s in res["sections"]]
    print("PASS detected %d sections" % len(res["sections"]))
    expect = [
        ("Synthetic Paper Title", "title"),
        ("Introduction", "introduction"),
        ("Materials and Methods", "method"),
        ("Data", "data"),
        ("Model", "method"),
        ("Results", "results"),
        ("Discussion", "discussion"),
        ("Conclusion", "conclusion"),
        ("References", "reference"),
    ]
    got = [(h, r) for h, r in heads]
    # role checks for the ones we care about
    by_heading = {s["heading"]: s for s in res["sections"]}
    for heading, role in expect:
        if heading not in by_heading:
            ok = False
            print("FAIL missing heading: %s" % heading)
        else:
            actual = by_heading[heading]["role_guess"]
            status = "PASS" if actual == role else "WARN"
            print("%s %s -> role_guess=%s (expect %s)" % (status, heading, actual, role))
            if actual != role:
                ok = False
    return ok


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="section_split.py",
        description="Deterministic plain-text section splitter (heading detection + role guess seed).",
    )
    p.add_argument("input", nargs="?", help="UTF-8 text file; omit to read stdin")
    p.add_argument("--out", metavar="FILE", help="write JSON report to FILE instead of stdout")
    p.add_argument("--self-test", action="store_true", help="run self-contained checks and exit")
    args = p.parse_args(argv)

    if args.self_test:
        sys.exit(0 if self_test() else 1)

    if args.input:
        try:
            with open(args.input, "r", encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            print("error: cannot read input: %s" % exc, file=sys.stderr)
            return 2
    else:
        text = sys.stdin.read()

    res = split_text(text)
    res["file"] = args.input or "<stdin>"
    out = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(out + "\n")
        except OSError as exc:
            print("error: cannot write output: %s" % exc, file=sys.stderr)
            return 2
    else:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
