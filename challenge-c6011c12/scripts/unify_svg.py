#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""unify_svg.py — 把多张 SVG 按 style_config.json 统一配色/字体/线宽（可编辑 SVG 兜底）

用途：当 image_generate 只能产出 PNG、无法直接产出可编辑 SVG 时，用本脚本对
SVG 源文件做「同款样式替换」——只改视觉属性（fill/stroke 颜色、字体、线宽），
保留全部元素、位置、结构与文字内容，保证「可编辑 SVG」可交付。

用法：
  python unify_svg.py <style_config.json> <输出目录> <svg1> [svg2 ...]
  python unify_svg.py --self-test

style_config.json（F1 SKILL.md 模板）：
  {"style_rules": {"palette": ["#1f77b4","#d62728"], "font": "Arial",
                   "min_line_width_pt": 0.5, "min_font_size": 12}}
"""
import json
import os
import re
import sys

_ATTR = re.compile(r'\b(fill|stroke)\s*=\s*("([^"]+)"|\'([^\']+)\')')
_HEX = re.compile(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b")
_STYLE_CSS = re.compile(r'(style=)(["\'])(.*?)\2')
_CSS_COLOR = re.compile(r'(fill|stroke)\s*:\s*(#[0-9a-fA-F]{3,8})\b')


def _hex_key(color):
    c = str(color).strip().lower().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if re.fullmatch(r"[0-9a-f]{6}", c):
        return "#" + c
    return None


def _attr_value(m):
    """fill="x" 或 fill='x' 两式兼容，返回属性值。"""
    return m.group(3) if m.group(3) is not None else m.group(4)


def _set_attr(tag, name, value):
    """在 <tag ...> 上设置/覆盖属性（不破坏原有引号风格，统一用双引号）。"""
    body = tag
    m = re.search(rf'\b{name}\s*=\s*"[^"]*"', body)
    if m:
        return body[:m.start()] + f'{name}="{value}"' + body[m.end():]
    return body.rstrip() + f' {name}="{value}"'


def _replace_terms(text, terms):
    """把 <text> 内容里的源词替换为目标词（长词优先）。
    内容按「文本片段 vs 标签片段」切分，只替换文本片段——嵌套 <tspan> 的标签结构原样保留，
    绝不改动属性/结构，避免破坏 SVG。"""
    items = sorted(terms.items(), key=lambda kv: len(str(kv[0])), reverse=True)

    def apply(content):
        for src, tgt in items:
            content = content.replace(str(src), str(tgt))
        return content

    def process_content(content):
        out, pos = [], 0
        for m in re.finditer(r"<[^>]*>", content):
            out.append(apply(content[pos:m.start()]))
            out.append(m.group(0))
            pos = m.end()
        out.append(apply(content[pos:]))
        return "".join(out)

    text = re.sub(r"(<text\b[^>]*>)(.*?)(</text>)",
                  lambda m: m.group(1) + process_content(m.group(2)) + m.group(3), text, flags=re.DOTALL)
    return text


def unify(svg_path, style, outdir):
    with open(svg_path, encoding="utf-8") as f:
        text = f.read()
    rules = style.get("style_rules", {}) if isinstance(style, dict) else {}
    palette = rules.get("palette") or []

    # 1) 按出现顺序收集现有 hex 色（属性式 + style CSS 式），映射到 palette（循环取色）
    existing = []
    for m in _ATTR.finditer(text):
        k = _hex_key(_attr_value(m))
        if k and k not in existing:
            existing.append(k)
    for m in _STYLE_CSS.finditer(text):
        for mm in _CSS_COLOR.finditer(m.group(3)):
            k = _hex_key(mm.group(2))
            if k and k not in existing:
                existing.append(k)
    color_map = {}
    if palette:
        color_map = {existing[i]: palette[i % len(palette)] for i in range(len(existing))}

    # 2) 替换 fill/stroke 颜色（属性式，保持原引号风格）
    if color_map:
        def _repl(m):
            k = _hex_key(_attr_value(m))
            if k in color_map:
                q = '"' if m.group(3) is not None else "'"
                return f'{m.group(1)}={q}{color_map[k]}{q}'
            return m.group(0)
        text = _ATTR.sub(_repl, text)

        # 2b) style="fill:#..;stroke:#.." CSS 式颜色同步映射
        def _css_repl(m):
            css = m.group(3)
            def _rep(mm):
                k = _hex_key(mm.group(2))
                return f"{mm.group(1)}:{color_map[k]}" if k in color_map else mm.group(0)
            css2 = _CSS_COLOR.sub(_rep, css)
            return m.group(1) + m.group(2) + css2 + m.group(2)
        text = _STYLE_CSS.sub(_css_repl, text)

    # 3) 字体统一（仅 <text> 元素）
    font = rules.get("font")
    if font:
        text = re.sub(r'<text\b([^>]*)>',
                      lambda m: "<text" + _set_attr(m.group(1), "font-family", font) + ">", text)

    # 4) 字号下限（<text> 的 font-size，兼容 px/pt 单位，保留原单位）
    min_fs = rules.get("min_font_size")
    if min_fs is not None:
        text = re.sub(r'(<text\b[^>]*?font-size=")([\d.]+)([a-z%]*?)(")',
                      lambda m: m.group(1) + f"{max(float(m.group(2)), float(min_fs)):g}" + m.group(3) + m.group(4), text)

    # 5) 线宽下限（兼容单位）
    min_lw = rules.get("min_line_width_pt")
    if min_lw is not None:
        text = re.sub(r'stroke-width="([\d.]+)([a-z%]*?)"',
                      lambda m: f'stroke-width="{max(float(m.group(1)), float(min_lw)):g}{m.group(2)}"', text)

    # 6) 术语对照替换（terms: {源词: 目标词}，只改 <text>/<tspan> 纯文本内容，不动属性/结构）
    terms = style.get("terms") or {}
    if terms:
        text = _replace_terms(text, terms)

    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, os.path.basename(svg_path))
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    return {"svg": out, "colors_mapped": color_map, "n_elements": text.count("<")}


def main(argv):
    if argv and argv[0] == "--self-test":
        return self_test()
    if len(argv) < 3:
        print("用法: unify_svg.py <style_config.json> <输出目录> <svg1> [svg2 ...]", file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as f:
        style = json.load(f)
    outdir = argv[1]
    report = {"files": []}
    for svg in argv[2:]:
        if not os.path.exists(svg):
            report["files"].append({"svg": svg, "error": "not_found"})
            continue
        try:
            r = unify(svg, style, outdir)
            report["files"].append(r)
        except Exception as e:
            report["files"].append({"svg": svg, "error": str(e)})
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def self_test():
    import tempfile
    d = tempfile.mkdtemp(prefix="unifysvg_")
    a = os.path.join(d, "a.svg")
    b = os.path.join(d, "b.svg")
    with open(a, "w", encoding="utf-8") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="10" height="10" fill="#ff0000" stroke="#0000ff" stroke-width="0.3"/><text x="1" y="5" font-size="8" fill="#ff0000">A</text></svg>')
    with open(b, "w", encoding="utf-8") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg"><circle cx="5" cy="5" r="4" fill="#00ff00" stroke="#ff0000" stroke-width="0.2"/></svg>')
    style = {"style_rules": {"palette": ["#1f77b4", "#d62728"], "font": "Arial",
                             "min_line_width_pt": 0.5, "min_font_size": 12}}
    cfg = os.path.join(d, "style.json")
    json.dump(style, open(cfg, "w", encoding="utf-8"))
    out = os.path.join(d, "out")
    r = json.loads("\n".join(_capture(cfg, out, a, b)))
    ok = all("svg" in f for f in r["files"]) and all(not f.get("error") for f in r["files"])
    # 校验：颜色已映射、线宽已到 0.5、字号已到 12
    ta = open(os.path.join(out, "a.svg"), encoding="utf-8").read()
    checks = {
        "palette_applied": "#1f77b4" in ta,
        "line_width_floor": 'stroke-width="0.5"' in ta,
        "font_floor": 'font-size="12"' in ta,
        "font_family": 'font-family="Arial"' in ta,
    }
    ok = ok and all(checks.values())
    # —— 红蓝对抗回归：嵌套 tspan 的术语替换不得破坏标签属性 ——
    c = os.path.join(d, "c.svg")
    with open(c, "w", encoding="utf-8") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg"><text x="2" y="9">'
                '<tspan fill="x">Outer<tspan fill="y">Inner</tspan>tail</tspan></text></svg>')
    st2 = {"style_rules": {"palette": ["#1f77b4"]}, "terms": {"Inner": "内部", "fill": "FILL_X", "Outer": "外部"}}
    cfg2 = os.path.join(d, "style2.json")
    json.dump(st2, open(cfg2, "w", encoding="utf-8"))
    rr = json.loads("\n".join(_capture(cfg2, out, c)))
    tc = open(os.path.join(out, "c.svg"), encoding="utf-8").read()
    ok = ok and 'fill="x"' in tc and 'fill="y"' in tc and "内部" in tc
    # —— 红蓝对抗回归：单引号属性与 CSS style 的颜色必须被映射 ——
    d2 = os.path.join(d, "d2.svg")
    with open(d2, "w", encoding="utf-8") as f:
        f.write("<svg xmlns='http://www.w3.org/2000/svg'><rect fill='#ff0000'/></svg>"
                '<rect style="fill:#00ff00"/></svg>')
    rr2 = json.loads("\n".join(_capture(cfg, out, d2)))
    td = open(os.path.join(out, "d2.svg"), encoding="utf-8").read()
    ok = ok and "fill='#1f77b4'" in td and "fill:#d62728" in td
    print("SELF_TEST", "PASS" if ok else "FAIL", json.dumps(checks, ensure_ascii=False))
    return 0 if ok else 1


def _capture(cfg, out, *svgs):
    import subprocess
    r = subprocess.run([sys.executable, __file__, cfg, out, *svgs], capture_output=True, text=True)
    return [r.stdout.strip()]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
