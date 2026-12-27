#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_extract.py — 论文 PDF 文本/图表注/章节结构提取（P1 论文转 PPT 用）

用法：pdf_extract.py <paper.pdf> <outdir>
产出：
  paper.txt        分页纯文本（页间用 \f 分隔）
  captions.json    图/表编号 + 图注 + 所在页（供证据映射）
  sections.json    章节标题 + 所在页（供主线提取）
依赖 pdftotext（poppler）；缺失时退回 Python 逐页抽文本（仅解码，无布局）。
"""
import json
import os
import re
import shutil
import subprocess
import sys


def _extract_text_pages(pdf):
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            r = subprocess.run([pdftotext, "-layout", pdf, "-"], check=True, capture_output=True, timeout=120)
            return r.stdout.decode("utf-8", "replace")
        except Exception:
            pass
    # 回退：逐页（依赖 pypdf/PyPDF2）
    text = ""
    try:
        from pypdf import PdfReader
    except Exception:
        try:
            from PyPDF2 import PdfReader
        except Exception:
            return text
    reader = PdfReader(pdf)
    for page in reader.pages:
        text += (page.extract_text() or "") + "\n\f\n"
    return text


def main():
    if len(sys.argv) < 3:
        print("用法: pdf_extract.py <paper.pdf> <outdir>", file=sys.stderr)
        return 2
    pdf, outdir = sys.argv[1], sys.argv[2]
    if not os.path.exists(pdf):
        print(json.dumps({"error": f"PDF 不存在: {pdf}", "pages": 0, "captions": 0, "sections": 0},
                         ensure_ascii=False))
        return 1
    os.makedirs(outdir, exist_ok=True)
    text = _extract_text_pages(pdf)
    with open(os.path.join(outdir, "paper.txt"), "w", encoding="utf-8") as f:
        f.write(text)

    pages = text.split("\f")
    captions = []
    sections = []
    # 图注编号兼容：Fig./Figure 1、Fig 4A、Figure S1（补充图）、Table 3
    cap_re = re.compile(r"((?:Fig(?:ure)?\.?|Table)\s*[Ss]?\d+[a-zA-Z]?)\b[.:]?\s*(.{0,200})", re.IGNORECASE)
    # 章节标题兼容：英文 "1. Introduction"、中文 "1 引言"、"2.1 实验方法"
    sec_re = re.compile(r"^\s*(\d+(?:\.\d+)*\.?\s+[\u4e00-\u9fffA-Z][\u4e00-\u9fffA-Za-z -]{1,60})\s*$")
    for i, page in enumerate(pages, 1):
        for m in cap_re.finditer(page):
            kind = "figure" if m.group(1).lower().startswith(("fig",)) else "table"
            captions.append({"page": i, "id": m.group(1).strip(), "kind": kind,
                             "caption": m.group(2).strip()[:300]})
        for m in sec_re.finditer(page):
            sections.append({"page": i, "heading": m.group(1).strip()})

    with open(os.path.join(outdir, "captions.json"), "w", encoding="utf-8") as f:
        json.dump(captions, f, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "sections.json"), "w", encoding="utf-8") as f:
        json.dump(sections, f, ensure_ascii=False, indent=2)

    print(json.dumps({"pages": len(pages), "captions": len(captions), "sections": len(sections),
                      "paper_txt": os.path.join(outdir, "paper.txt")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
