# 论文转学术 PPT Skill

从论文提取主线，设计页级主张与图表引用，按模板生成可编辑演示稿与讲解备注，保留页级证据映射并校验导出渲染。

## 文件分工

- `SKILL.md` — 入口：五步工作流、证据映射规则、异常处理。
- `scripts/pdf_extract.py` — 论文分页文本 / 图表注 / 章节结构提取。
- `scripts/deck_tool.py` — build / info / check 命令。
- `scripts/make_result.py` — 从 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果。
- `examples/` — 带证据映射的 deck spec 示例 + 说明。

## 依赖

python-pptx（缺失时 `pip install python-pptx`）、pdftotext(poppler)、LibreOffice(soffice)；Python 3.10+。

## 适用与限制

适用：论文 PDF + 模板 → 可讲、可核验、可编辑的学术 PPT。
不适用：论文精读结论生成、科研绘图美化、学术写作润色。
限制：图表无法提取时引用原图；公式为图片时截图引用不 OCR；PDF 加密时如实报 status=partial。
