---
name: research-stats-analysis
description: 统计分析与结果解读 Skill：先校验统计假设（正态性、方差齐性），再按数据分布与研究设计选检验，给出 p 值、自由度、效应量与置信区间，并区分统计显著与实际意义。所有数值由确定性脚本 /skills/weekly-skill/scripts/sci_data.py 精确计算，模型负责读数据字典、构造分析计划、解读结果、如实报告，不套错检验、不凑 p 值。
---

# 统计分析与结果解读 Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：科研数据表（CSV/SQLite）+ 数据字典 + 分析任务（比什么、测什么关联）。
输出：描述统计、假设检验、效应量、置信区间与结果解释 + result.json。

**不处理**：实验方案设计、样本量估算、论文写作。**不做**方法创新，只保证方法用对、数字算对、口径讲清。

## 硬规则

1. **先读数据字典与任务**，确认字段单位（μg vs mg）、类型（字符串 vs 数值）、分组与设计结构（独立/配对/多组）。
2. **先清洗后统计**：缺失、异常、重复未处理前不进入计算；删了多少行、按什么规则必须记录。
3. **先验假设再选检验**：正态性（Shapiro，n≤5000）与方差齐性（Levene）决定参数/非参数；三组以上用 ANOVA/Kruskal，不得塞进两样本 t 检验；配对结构用配对检验。
4. **给效应量与置信区间**，不只给 p 值；p=0.04 不等于"证明有效"。
5. **多重比较必须校正**（Bonferroni / BH-FDR），不得靠反复换方法凑显著。
6. **数值口径**：p 值、自由度、效应量、CI 由脚本算，单位与有效数字保持一致；save by value，不按印象取整。

## 工作流

### Step 0 读任务与契约
读 `/input/case.json`（case_id、output_contract）与 `task.md`，`ls` 定位数据与字典。

### Step 1 检查数据
```
python3 /skills/weekly-skill/scripts/sci_data.py inspect <数据路径>
```
确认列类型、缺失、分组值；对照字典确认单位。

### Step 2 必要时清洗（记录口径）
发现影响统计的缺失/异常/重复，先 `clean` 并在 result 记录规则与影响行数。**不静默删**。

### Step 3 构造分析计划并计算
按任务写 plan.json，交给脚本：
```
python3 /skills/weekly-skill/scripts/sci_data.py stats <数据路径> <plan.json> <输出目录>
```
plan.json 关键字段：
```json
{
  "describe_columns": ["连续变量1", "连续变量2"],
  "compare": {"column": "连续变量", "group_column": "分组列", "groups": ["A","B"], "paired": false},
  "correlate": {"x": "变量1", "y": "变量2", "method": "auto"},
  "categorical": {"x": "分类列1", "y": "分类列2"}
}
```
脚本输出 `stats.json`，含：

- **描述统计**：n、缺失数、mean/std/median/min/max/q1/q3、偏度峰度、Shapiro 正态性。
- **两两比较**：自动做正态性+Levene → 选 t 检验 / Welch / Mann-Whitney U / 配对 t / Wilcoxon；给出 t(df)、p、Cohen's d 及其 CI、均值差 CI；非参数给 rank-biserial r。
- **多组比较**：ANOVA（含 η²）或 Kruskal-Wallis；组数>2 自动做两两事后比较，并给 Bonferroni 与 BH-FDR 校正后 p。
- **相关**：pearson 或 spearman（按正态性自动选），给 r、p。
- **分类关联**：卡方（含 Cramér's V）或 2×2 Fisher 精确检验（含 OR）。

### Step 4 解读（写入 result 的 interpretation）
- **方法依据**：为什么用这个检验（正态性/方差/设计），写进 result。
- **统计 vs 实际**：显著≠有意义，结合效应量大小与 CI 判断；CI 是参数估计区间，不是个体取值范围。
- **不适用条件与剩余不确定**：样本量小、假设不满足、单位不明等，明确标注。
- **需要人工确认**的环节单独列出。

### Step 5 写 result.json 收尾
1. 按 output_contract 逐字段填 mapping.json，stats.json 内容 save by value。
2. `python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json`
3. 复制 stats.json、清洗记录、plan.json 到 `/app/output/`。
4. status/sources/uncertainty/change_records 如实写。

## 方法选择速查（脚本自动执行，模型需能解释）

| 情形 | 检验 | 效应量 |
|---|---|---|
| 2 组独立、正态、方差齐 | 独立样本 t 检验 | Cohen's d + CI |
| 2 组独立、正态、方差不齐 | Welch t 检验 | Cohen's d + CI |
| 2 组独立、非正态 | Mann-Whitney U | rank-biserial r |
| 2 组配对、正态 | 配对 t 检验 | Cohen's d（差值） |
| 2 组配对、非正态 | Wilcoxon 符号秩 | — |
| ≥3 组独立、正态 | 单因素 ANOVA | η² |
| ≥3 组独立、非正态 | Kruskal-Wallis | — |
| 2 连续变量 | Pearson/Spearman | r |
| 2 分类变量 | 卡方 / 2×2 Fisher | Cramér's V / OR |

## 异常处理

| 情况 | 处置 |
|---|---|
| 样本量不足（n<3 或组内 n<2） | 脚本返回 error，status=partial，说明，不硬算 |
| 组内方差为零 | 脚本如实标记，检验不可用 |
| 缺失比例过高 | 先清洗并在 uncertainty 说明影响 |
| 假设不成立 | 用非参数并写明原因 |
| 字段单位不明 | 不硬算，uncertainty 写明 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/sci_data.py inspect <数据>
python3 /skills/weekly-skill/scripts/sci_data.py clean <数据> <rules.json> <out>
python3 /skills/weekly-skill/scripts/sci_data.py stats <数据> <plan.json> <out>
python3 /skills/weekly-skill/scripts/sci_data.py plot  <数据> <plan.json> <out>
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
```
依赖 pandas/numpy/scipy/matplotlib（运行时已预装）。
