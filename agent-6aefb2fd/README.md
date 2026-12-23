# 多步骤数据分析 Skill

把「导入→清洗→统计→出图→报告」五段串成一条可复跑、可核对证据链的流水线。

## 文件分工

- `SKILL.md` — 入口：五步工作流、编排要点、异常处理。
- `scripts/sci_data.py` — 确定性引擎：pipeline 一键编排 + inspect/clean/stats/plot 分步子命令。
- `scripts/make_result.py` — 从 case.json 的 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果说明。
- `examples/` — 三组样例 + 编排配置 + 最小调用示例。

## 依赖

pandas、numpy、scipy、matplotlib（运行时 scientific-python 预装）；Python 3.10+。

## 适用条件与限制

适用：表格式科研数据的端到端分析（清洗→统计→可视化→报告）。
不适用：实验设计、论文写作、图表后期美化。
限制：每段产物落盘、可回退；部分段失败时保留已完成产物并如实标记 status=partial。
