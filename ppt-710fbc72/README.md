# 学术 PPT 模板与格式适配 Skill

把内容真实套进指定模板的母版/版式/占位符，保留主题字体与主题色，整册一致，渲染 PDF 校验。

## 文件分工

- `SKILL.md` — 入口：五步工作流、版式约束与批量一致性要点、异常处理。
- `scripts/deck_tool.py` — info / build / edit / check 四命令。
- `scripts/make_result.py` — 从 case.json 的 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果。
- `examples/` — 模板适配 spec 示例 + 说明。

## 依赖

python-pptx（缺失时 `pip install python-pptx`）、LibreOffice(soffice)；Python 3.10+。

## 适用与限制

适用：内容 → 指定 .pptx 模板的版式适配与导出校验。
不适用：论文精读、科研绘图算法、文字润色。
限制：模板缺版式时用最接近版式并记录替代方案；字体缺失时保留主题字体名并如实标注渲染回退。
