#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deck_tool.py — 学术 PPT 构建/编辑/校验共享底座（P1 论文转PPT / P2 生成编辑 / P3 模板适配）

确定性工具：由结构化大纲构建可编辑 pptx、真实继承模板母版与版式、按需编辑、渲染 PDF 校验。
弱模型只负责读论文/材料、组织大纲与证据映射、调用脚本、核对渲染结果，不手写 pptx XML。

子命令：
  build <spec.json> <outdir>            从大纲+模板构建 pptx，渲染 PDF，写 evidence_map 与报告
  edit  <spec.json> <in.pptx> <outdir>  基于已有 pptx 做局部编辑（改文字/增删页），渲染 PDF
  info  <deck.pptx>                     列出母版/版式/占位符/页结构
  check <deck.pptx> <outdir>            渲染 PDF、核对页数、写校验报告
  --self-test

依赖：python-pptx（缺失时脚本会在运行时提示 pip install python-pptx）；渲染需 LibreOffice(soffice)。
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zlib

try:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    HAS_PPTX = True
except Exception:
    HAS_PPTX = False


DEFAULT_STYLE = {"font_name": None, "title_size": 26, "body_size": 15, "min_size": 11, "accent": None}
MAX_BULLETS = 6  # 单页要点上限，防止溢出
TOTAL_CHAR_LIMIT = 360  # 单页正文字符上限（超出自动降字号）


def _json_safe(o):
    if isinstance(o, (bool, int, float, str)) or o is None:
        return o
    return str(o)


def _require_pptx():
    global HAS_PPTX, Presentation, Inches, Pt, RGBColor
    if not HAS_PPTX:
        # 运行时自动安装兜底（环境可能未预装 python-pptx）
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                            "--disable-pip-version-check", "python-pptx"],
                           check=False, timeout=180, capture_output=True)
            from pptx import Presentation as _P
            from pptx.util import Inches as _I, Pt as _Pt
            from pptx.dml.color import RGBColor as _R
            Presentation, Inches, Pt, RGBColor = _P, _I, _Pt, _R
            HAS_PPTX = True
        except Exception:
            HAS_PPTX = False
    if not HAS_PPTX:
        print(json.dumps({"error": "python-pptx 未安装且自动安装失败；请在 result.json 如实标注，不要伪造 pptx 产物"}, ensure_ascii=False))
        sys.exit(2)


_LAYOUT_KEYWORD_PRIORITY = [
    ("section", ["section", "章节", "节"]),
    ("title", ["title", "标题", "封面"]),
    ("two", ["two", "comparison", "对比", "两栏"]),
    ("content", ["content", "内容", "正文", "body"]),
    ("blank", ["blank", "空白"]),
]


def _find_layout(prs, name_or_idx):
    layouts = prs.slide_layouts
    if not layouts:
        return None
    if name_or_idx is None:
        return layouts[0]
    if isinstance(name_or_idx, int):
        return layouts[name_or_idx] if 0 <= name_or_idx < len(layouts) else layouts[0]
    s = str(name_or_idx).strip().lower()
    # 1) 精确名匹配
    for l in layouts:
        if (l.name or "").strip().lower() == s:
            return l
    # 2) 子串匹配（spec 名含于布局名，如 "Title" ⊂ "Title and Content"）
    for l in layouts:
        if s in (l.name or "").lower():
            return l
    # 3) 关键词优先级（英文+中文，如"封面→Title Slide"、"章节→Section Header"）
    for _role, kws in _LAYOUT_KEYWORD_PRIORITY:
        if any(kw in s for kw in kws):
            for l in layouts:
                if any(kw in (l.name or "").lower() for kw in kws):
                    return l
    # 4) 兜底：含 title 的布局，否则第一个
    for l in layouts:
        if "title" in (l.name or "").lower():
            return l
    return layouts[0]


def _apply_style(run, style, is_title, size_override=None):
    if style.get("font_name"):
        run.font.name = style["font_name"]
    size = size_override or (style["title_size"] if is_title else style["body_size"])
    run.font.size = Pt(max(int(size), int(style["min_size"])))
    if style.get("accent"):
        try:
            run.font.color.rgb = RGBColor.from_string(str(style["accent"]).lstrip("#"))
        except Exception:
            pass


def _set_text(tf, text, style, is_title):
    tf.word_wrap = True
    tf.text = ""
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = str(text or "")
    _apply_style(run, style, is_title)


def _set_bullets(tf, bullets, style):
    tf.word_wrap = True
    tf.text = ""  # 先清空旧段落，避免编辑时旧要点残留/追加
    if isinstance(bullets, str):
        # 纯字符串 body/bullets：视为单条要点，不能逐字符拆分
        bullets = [{"text": bullets, "level": 0}]
    items = []
    for b in bullets:
        items.append(b if isinstance(b, dict) else {"text": str(b), "level": 0})
    total_chars = sum(len(str(it.get("text") or "")) for it in items)
    # 超长自动降字号，避免溢出
    shrink = 1.0
    if total_chars > TOTAL_CHAR_LIMIT:
        shrink = max(0.72, TOTAL_CHAR_LIMIT / max(total_chars, 1))
    first = True
    for it in items[:MAX_BULLETS]:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.text = str(it.get("text") or "")
        try:
            p.level = int(it.get("level", 0))
        except (TypeError, ValueError):
            p.level = 0
        size = max(int(style["body_size"] * shrink), int(style["min_size"]))
        for run in p.runs:
            _apply_style(run, style, is_title=False, size_override=size)


_TITLE_PH_TYPES = {3, 4, 5, 13}  # CENTER_TITLE/SUBTITLE/VERTICAL_TITLE/TITLE


def _ph_type_int(ph):
    """把占位符类型归一化成 int，兼容各版本 python-pptx 的枚举实现（Enum/IntEnum/EnumerationMember/纯 int）。"""
    t = ph.placeholder_format.type
    for v in (t, getattr(t, "value", None)):
        if isinstance(v, int):
            return v
        try:
            return int(v)
        except (TypeError, ValueError):
            continue
    # 兜底：EnumerationMember 的 name 含数字时尝试解析（极少见）
    return None


def _find_body_placeholder(slide):
    """按占位符类型找正文/内容占位符（不硬编码 idx 1/0）：
    先正文文本 BODY(2)/VERTICAL_BODY(6)，再通用对象 OBJECT(7)，最后非标题占位符兜底。"""
    for want in ((2, 6), (7,)):
        for ph in slide.placeholders:
            try:
                if _ph_type_int(ph) in want:
                    return ph
            except Exception:
                continue
    for ph in slide.placeholders:
        try:
            if _ph_type_int(ph) not in _TITLE_PH_TYPES:
                return ph
        except Exception:
            continue
    return None


def _fill_slide(slide, spec, style):
    warnings_list = []
    title = spec.get("title")
    body = spec.get("bullets") or spec.get("body") or []
    if title:
        ph = slide.shapes.title
        if ph is not None:
            _set_text(ph.text_frame, title, style, is_title=True)
        else:
            box = slide.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(9.0), Inches(1.0))
            _set_text(box.text_frame, title, style, is_title=True)
    if body:
        if len(body) > MAX_BULLETS:
            warnings_list.append(f"要点 {len(body)} 条超过上限 {MAX_BULLETS}，仅写入前 {MAX_BULLETS} 条")
        ph = _find_body_placeholder(slide)
        if ph is not None:
            _set_bullets(ph.text_frame, body, style)
        else:
            box = slide.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(8.8), Inches(5.0))
            _set_bullets(box.text_frame, body, style)
    return warnings_list


def _render_pdf(pptx_path, outdir):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    try:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", outdir, pptx_path],
                       check=True, capture_output=True, timeout=180)
        pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
        return pdf if os.path.exists(pdf) else None
    except Exception:
        return None


def build(spec, outdir):
    _require_pptx()
    os.makedirs(outdir, exist_ok=True)
    template = spec.get("template")
    if template and os.path.exists(template):
        prs = Presentation(template)
        template_used = os.path.abspath(template)
    else:
        prs = Presentation()
        template_used = None
    style = dict(DEFAULT_STYLE)
    style.update(spec.get("style") or {})
    slides_spec = spec.get("slides") or []
    evidence_map = []
    warnings_all = []
    for i, ss in enumerate(slides_spec):
        if not isinstance(ss, dict):
            warnings_all.append(f"第 {i + 1} 页规范不是对象（{str(ss)[:40]}），已跳过")
            continue
        layout = _find_layout(prs, ss.get("layout"))
        slide = prs.slides.add_slide(layout)
        warnings_all.extend(_fill_slide(slide, ss, style) or [])
        if ss.get("notes"):
            try:
                slide.notes_slide.notes_text_frame.text = ss["notes"]
            except Exception:
                pass
        evidence_map.append({"slide": i + 1, "title": ss.get("title", ""), "evidence": ss.get("evidence")})
    out_pptx = os.path.join(outdir, "output.pptx")
    prs.save(out_pptx)
    pdf = _render_pdf(out_pptx, outdir)
    with open(os.path.join(outdir, "evidence_map.json"), "w", encoding="utf-8") as f:
        json.dump(evidence_map, f, ensure_ascii=False, indent=2, default=_json_safe)
    report = {"slides": len(slides_spec), "pptx": out_pptx, "pdf": pdf,
              "evidence_map": os.path.join(outdir, "evidence_map.json"),
              "template_requested": template, "template_used": template_used,
              "warnings": warnings_all,
              "render_status": "pdf_rendered" if pdf else "pdf_not_rendered"}
    with open(os.path.join(outdir, "build_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=_json_safe)
    return report


def edit(spec, in_pptx, outdir):
    _require_pptx()
    os.makedirs(outdir, exist_ok=True)
    prs = Presentation(in_pptx)
    style = dict(DEFAULT_STYLE)
    style.update(spec.get("style") or {})
    changes = []
    # 改文字：按 slide 序号 + placeholder 类型
    for chg in spec.get("edits") or []:
        if not isinstance(chg, dict):
            changes.append({"action": "skip", "reason": "edit_spec_not_object", "edit": str(chg)[:40]})
            continue
        if chg.get("slide") is None:
            changes.append({"action": "skip", "reason": "slide_missing", "edit": str(chg)[:60]})
            continue
        if not isinstance(chg.get("slide"), int) or isinstance(chg.get("slide"), bool):
            changes.append({"action": "skip", "reason": "slide_not_int", "slide": str(chg.get("slide"))[:20]})
            continue
        idx = chg.get("slide") - 1
        if idx < 0 or idx >= len(prs.slides):
            changes.append({"action": "skip", "reason": "slide_index_out_of_range", "slide": chg.get("slide")})
            continue
        slide = prs.slides[idx]
        if chg.get("title") is not None:
            if slide.shapes.title is not None:
                _set_text(slide.shapes.title.text_frame, chg["title"], style, is_title=True)
                changes.append({"action": "set_title", "slide": chg["slide"]})
            else:
                changes.append({"action": "skip", "reason": "no_title_placeholder", "slide": chg["slide"]})
        if chg.get("bullets"):
            # 用类型匹配找正文占位符（BODY/VERTICAL_BODY→OBJECT→非标题兜底），不硬编码 idx 1/0
            ph = _find_body_placeholder(slide)
            if ph is None:
                ph = slide.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(8.8), Inches(5.0))
            _set_bullets(ph.text_frame, chg["bullets"], style)
            changes.append({"action": "set_bullets", "slide": chg["slide"]})
        if chg.get("notes") is not None:
            try:
                slide.notes_slide.notes_text_frame.text = chg["notes"]
                changes.append({"action": "set_notes", "slide": chg["slide"]})
            except Exception:
                pass
    # 增页
    warnings_add = []
    for add in spec.get("add_slides") or []:
        if not isinstance(add, dict):
            changes.append({"action": "skip", "reason": "add_slide_spec_not_object", "spec": str(add)[:40]})
            continue
        layout = _find_layout(prs, add.get("layout"))
        slide = prs.slides.add_slide(layout)
        warnings_add.extend(_fill_slide(slide, add, style) or [])
        if add.get("notes"):
            try:
                slide.notes_slide.notes_text_frame.text = add["notes"]
            except Exception:
                pass
        changes.append({"action": "add_slide", "title": add.get("title", "")})
    # 删页（倒序）；混合类型安全排序（int 排前，非 int 排后）
    def _sort_key(x):
        return (0, x) if isinstance(x, int) and not isinstance(x, bool) else (1, str(x))

    for del_idx in sorted(spec.get("remove_slides") or [], key=_sort_key, reverse=True):
        if not isinstance(del_idx, int) or isinstance(del_idx, bool):
            changes.append({"action": "skip", "reason": "invalid_slide_index", "slide": str(del_idx)})
            continue
        idx = del_idx - 1
        if 0 <= idx < len(prs.slides):
            rId = prs.slides._sldIdLst[idx].get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            prs.part.drop_rel(rId)
            prs.slides._sldIdLst.remove(prs.slides._sldIdLst[idx])
            changes.append({"action": "remove_slide", "slide": del_idx})
        else:
            changes.append({"action": "skip", "reason": "slide_index_out_of_range", "slide": del_idx})
    out_pptx = os.path.join(outdir, "output.pptx")
    prs.save(out_pptx)
    pdf = _render_pdf(out_pptx, outdir)
    report = {"in": in_pptx, "pptx": out_pptx, "pdf": pdf, "changes": changes,
              "warnings": warnings_add,
              "render_status": "pdf_rendered" if pdf else "pdf_not_rendered"}
    with open(os.path.join(outdir, "edit_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=_json_safe)
    return report


def _pdf_font_report(pdf):
    """检查 PDF 字体是否内嵌、是否含 Type3（未内嵌矢量字体）。"""
    if not pdf:
        return None
    try:
        raw = open(pdf, "rb").read()
    except Exception:
        return None
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.DOTALL):
        s = m.group(1).strip(b"\r\n")
        try:
            chunks.append(zlib.decompress(s))
        except Exception:
            chunks.append(s)
    blob = raw + b"\n" + b"\n".join(chunks)
    n_embed = len(re.findall(rb"/FontFile(?:2|3)?\b", blob))
    has_type3 = (b"/Type3" in blob) or (b"/FontType" in blob and b"/FontType 3" in blob)
    return {"embedded_font_refs": n_embed, "has_type3": has_type3, "fonts_embedded": n_embed > 0}


def info(deck):
    _require_pptx()
    prs = Presentation(deck)
    out = {"slide_size": {"w": prs.slide_width, "h": prs.slide_height},
           "n_slides": len(prs.slides),
           "layouts": [{"index": i, "name": l.name} for i, l in enumerate(prs.slide_layouts)],
           "slides": []}
    for i, s in enumerate(prs.slides):
        phs = []
        for ph in s.placeholders:
            phs.append({"idx": ph.placeholder_format.idx, "type": str(ph.placeholder_format.type)})
        title = s.shapes.title.text_frame.text if s.shapes.title is not None else ""
        out["slides"].append({"slide": i + 1, "layout": s.slide_layout.name, "title": title[:80], "placeholders": phs})
    return out


def check(deck, outdir):
    _require_pptx()
    os.makedirs(outdir, exist_ok=True)
    prs = Presentation(deck)
    n_slides = len(prs.slides)
    pdf = _render_pdf(deck, outdir)
    pdf_pages = None
    if pdf:
        try:
            from pypdf import PdfReader
            pdf_pages = len(PdfReader(pdf).pages)
        except Exception:
            try:
                import PyPDF2
                pdf_pages = len(PyPDF2.PdfReader(pdf).pages)
            except Exception:
                pdf_pages = None
    report = {
        "pptx": os.path.abspath(deck),
        "n_slides": n_slides,
        "opens": True,
        "pdf": pdf,
        "pdf_pages": pdf_pages,
        "page_count_match": (pdf_pages == n_slides) if pdf_pages is not None else None,
        "pdf_fonts": _pdf_font_report(pdf),
        "render_status": "pdf_rendered" if pdf else "pdf_not_rendered",
    }
    with open(os.path.join(outdir, "check_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=_json_safe)
    return report


def self_test():
    import tempfile
    d = tempfile.mkdtemp(prefix="deck_")
    spec = {"style": {"font_name": None, "title_size": 26, "body_size": 15},
            "slides": [
                {"layout": "Title Slide", "title": "A Study of X", "notes": "开场", "evidence": {"source": "paper.pdf", "location": "Abstract"}},
                {"layout": "Title and Content", "title": "Results", "bullets": ["finding one", "finding two", "finding three"], "notes": "讲结果", "evidence": {"source": "paper.pdf", "location": "Fig. 3"}},
                {"layout": "Section Header", "title": "Methods"},
            ]}
    with open(os.path.join(d, "spec.json"), "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False)
    r = build(spec, os.path.join(d, "out"))
    assert os.path.exists(r["pptx"])
    c = check(r["pptx"], os.path.join(d, "chk"))
    # —— 红蓝对抗回归：body 字符串不得逐字符拆分 ——
    rb = build({"slides": [{"layout": "Title and Content", "title": "R", "body": "three findings here"}]},
               os.path.join(d, "rb"))
    from pptx import Presentation
    body_ph = _find_body_placeholder(Presentation(rb["pptx"]).slides[0])
    assert body_ph.text_frame.text == "three findings here", "body 字符串被逐字符拆分"
    # —— 红蓝对抗回归：edit 缺 slide 键不得崩溃 ——
    re_ = edit({"edits": [{"title": "X"}]}, r["pptx"], os.path.join(d, "re"))
    assert any(ch["action"] == "skip" and ch["reason"] == "slide_missing" for ch in re_["changes"])
    # —— 红蓝对抗回归：slides=None / 非对象页 / 非对象增页 不得崩溃 ——
    rb2 = build({"slides": None}, os.path.join(d, "rb2"))
    assert rb2["slides"] == 0
    rb3 = build({"slides": [{"layout": "Title Slide", "title": "T"}, "oops"]}, os.path.join(d, "rb3"))
    assert any("不是对象" in w for w in rb3["warnings"])
    rb4 = edit({"add_slides": ["notadict"]}, rb3["pptx"], os.path.join(d, "rb4"))
    assert any(ch["action"] == "skip" and ch["reason"] == "add_slide_spec_not_object" for ch in rb4["changes"])
    print("SELF_TEST PASS")
    print(json.dumps({"build_slides": r["slides"], "render": r["render_status"], "page_match": c["page_count_match"]}, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="学术 PPT 构建/编辑/校验共享底座")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build"); p.add_argument("spec"); p.add_argument("outdir")
    p = sub.add_parser("edit"); p.add_argument("spec"); p.add_argument("in_pptx"); p.add_argument("outdir")
    p = sub.add_parser("info"); p.add_argument("deck")
    p = sub.add_parser("check"); p.add_argument("deck"); p.add_argument("outdir")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        if args.cmd == "build":
            print(json.dumps(build(_load(args.spec), args.outdir), ensure_ascii=False, indent=2, default=_json_safe))
        elif args.cmd == "edit":
            print(json.dumps(edit(_load(args.spec), args.in_pptx, args.outdir), ensure_ascii=False, indent=2, default=_json_safe))
        elif args.cmd == "info":
            print(json.dumps(info(args.deck), ensure_ascii=False, indent=2, default=_json_safe))
        elif args.cmd == "check":
            print(json.dumps(check(args.deck, args.outdir), ensure_ascii=False, indent=2, default=_json_safe))
        else:
            ap.print_help(); return 1
        return 0
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 2


def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


if __name__ == "__main__":
    sys.exit(main())
