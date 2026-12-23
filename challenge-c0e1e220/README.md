# 统计分析与结果解读 Skill

先校验统计假设，再按数据分布与研究设计选检验，给出 p 值、自由度、效应量与置信区间，区分统计显著与实际意义。

## 文件分工

- `SKILL.md` — 入口：五步工作流、方法选择速查表、解读规则、异常处理。
- `scripts/sci_data.py` — 确定性引擎：自动正态性/方差检验、t/Welch/MWU/ANOVA/Kruskal/配对检验、效应量（Cohen's d、η²、rank-biserial r、Cramér's V、OR）、置信区间、多重比较校正。
- `scripts/make_result.py` — 从 case.json 的 output_contract 生成 result.json。
- `SUBMISSION.md` — 好任务/好作品/好效果说明。
- `examples/` — 两独立组样例 + 分析计划 + 最小调用示例。

## 依赖

pandas、numpy、scipy、matplotlib（运行时 scientific-python 预装）；Python 3.10+。

## 适用条件与限制

适用：表格式科研数据的描述统计、组间比较、相关与分类关联及结果解读。
不适用：实验设计、样本量估算、论文写作。
限制：样本量不足、组内方差为零、假设不成立时脚本会如实报错或退回非参数并注明原因，不硬算。
