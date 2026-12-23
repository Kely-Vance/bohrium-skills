# 学术 PPT 生成与编辑 Skill

从论文/提纲生成页面骨架，支持内容编辑、图表插入与多轮迭代，模板与渲染约束下成稿。

## 文件分工

- `SKILL.md` — 入口：五步工作流、编辑迭代要点、异常处理。
- `scripts/deck_tool.py` — build / edit / info / check 四命令。
- `scripts/pdf_extract.py` — 论文文本/图表注/章节提取。
- `scripts/make_result.py` — 从 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果。
- `examples/` — 生成与编辑 spec 示例 + 说明。

## 依赖

python-pptx（缺失时 `pip install python-pptx`）、LibreOffice(soffice)、pdftotext(poppler)；Python 3.10+。

## 适用与限制

适用：论文/提纲 → 学术演示稿的生成、编辑、图表插入与迭代。
不适用：论文精读综述、科研绘图算法、文字润色。
限制：图表无数据时引用原图而非重绘；每轮版本需自行留档（脚本输出到独立目录）。
