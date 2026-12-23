# 科研数据可视化 Skill

把 CSV/SQLite 科研数据做成可投稿图件（图表选型→编码标注→发表级导出→逐元素校验）。

## 文件分工

- `SKILL.md` — 入口：七步工作流、图表选型决策表、标注/导出规则、异常处理。
- `scripts/sci_data.py` — 确定性引擎：inspect / clean / plot / stats 四命令。
- `scripts/make_result.py` — 从 case.json 的 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果说明。
- `examples/` — 合成样例数据 + 最小调用示例。

## 依赖与版本

pandas、numpy、scipy、matplotlib（运行时 scientific-python 预装）；Python 3.10+。

## 适用条件与限制

适用：表格式科研数据（CSV/SQLite/JSON）的分布/比较/相关/趋势/构成图。
不适用：实验设计、统计方法创新、图像后期美化、非结构化数据（需先转成表）。
限制：中文字体取决于运行环境（脚本自动检测并如实回报）；类别过多需分面或抽样。
