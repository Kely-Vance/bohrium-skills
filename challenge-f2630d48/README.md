# 科研绘图｜文字修正与中英双语排版 Skill

按给定正确文字/对照表修正标签、完成中英双语排版，保留原图形与逻辑关系。

## 文件分工

- `SKILL.md` — 入口：五步工作流、排版要点、异常处理。
- `scripts/check_labels.py` — 逐标签文字/语言版本核对 + 像素差异提示。
- `scripts/make_result.py` — 从 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果。
- `examples/` — 标签映射模板 + 说明。

## 依赖

Python 标准库 + PIL/numpy（运行时 scientific-python 自带）。生图工具以运行时 environment/resources.yaml 为准。

## 适用与限制

适用：科研图片标签的文字修正与中英双语排版（有给定正确文字/对照表）。
不适用：自行决定术语翻译、为缩短文字删限定语、改未要求语言版本。
限制：生图工具由运行环境提供；对照表缺某标签时不猜译、如实标注。
