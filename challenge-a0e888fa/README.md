# 科研数据清洗与处理 Skill

按数据字典与清洗工单处理缺失值、异常值、重复记录、存储/编码故障、单位与格式转换，输出字段级质量报告并保证报告数字与结果表一致。

## 文件分工

- `SKILL.md` — 入口：五步工作流、五类处理的判断口径、异常处理。
- `scripts/sci_data.py` — 确定性引擎：inspect / clean / stats / plot / pipeline。
- `scripts/make_result.py` — 从 case.json 的 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果说明。
- `examples/` — 注入故障的样例表 + 清洗规则 + 最小调用示例。

## 依赖

pandas、numpy、scipy、matplotlib（运行时 scientific-python 预装）；Python 3.10+。

## 适用条件与限制

适用：表格式科研数据的缺失/异常/重复/格式/单位清洗（有数据字典与工单的场景）。
不适用：统计建模、图表美化、实验设计。
限制：不插补缺失或无效源值（只标记）；单位/QC 规则缺失时如实标注"未换算"，不猜测。
