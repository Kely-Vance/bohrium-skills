# 科研绘图｜系列图素材与风格统一 Skill

指导生图模型按给定素材与参考样式统一系列图，输出可复用样式配置，保留科学内容与节点数。

## 文件分工

- `SKILL.md` — 入口：六步工作流、可复用样式配置模板、异常处理。
- `scripts/check_style.py` — SVG 配色/字体/节点数一致性校验。
- `scripts/make_result.py` — 从 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果。
- `examples/` — 样式配置模板 + 校验 config 示例。

## 依赖

Python 标准库 + PIL/numpy（运行时 scientific-python 自带）。生图工具以运行时 environment/resources.yaml 为准。

## 适用与限制

适用：系列科研插图的素材复用与风格统一（有素材/参考样式/对象说明）。
不适用：自行创造科学内容、追求特定审美风格。
限制：生图工具由运行环境提供；无生图工具时如实报 status=partial。
