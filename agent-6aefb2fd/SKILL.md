---
name: multistep-data-analysis
description: 多步骤科研数据分析 Skill：把「导入→清洗→统计→出图→报告」五段串成一条可复跑、可核对证据链的流水线。由确定性脚本 /skills/weekly-skill/scripts/sci_data.py 提供 pipeline 一键编排与分步子命令，模型负责读数据字典与任务、对齐字段、构造配置、逐段核对、如实报告，每步产物落盘可回退。
---

# 多步骤数据分析 Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：一批原始数据表（CSV/SQLite）+ 数据字典 + 分析需求（清洗口径、比较什么、画什么、报告用途）。
输出：清洗表、统计结果、图件、分析报告（正文数字/表格/图形同源）、逐段日志、result.json。

**不处理**：实验设计、论文写作、图表后期美化。本 Skill 专注多步编排的正确性与可复现性。

## 硬规则

1. **五段必须同环境串通**：导入→清洗→统计→出图→报告，每一步吃上一步的产物，不许跳步、不许另起炉灶。
2. **每步落盘**：原始快照、清洗规则、cleaned.csv、stats.json、figure.*、报告全部写文件，失败可定位可回退。
3. **口径一致**：报告里的数字、表格、图形必须来自同一份中间结果（save by value），不手写、不按印象。
4. **证据链完整**：删了多少行、按什么规则、异常怎么定，逐段记录；他人能按记录重跑出同一组数字。
5. **不静默丢数据、不插补无效源值**（与清洗题同口径）。
6. 先读 `/input/case.json`（case_id、output_contract）和 `task.md`，材料用 `ls` 定位，不假设文件名。

## 工作流

### Step 0 读任务与契约，盘点材料
- `/input/case.json` + `task.md`；`ls /input /app/work` 列出所有数据表、字典。
- 若多表：先做字段对齐，记录「表→主键→字段映射」，确认哪张表是主表、跨表主键怎么对。

### Step 1 数据导入与字段对齐
```
python3 /skills/weekly-skill/scripts/sci_data.py inspect <每张表路径>
```
对每张表记录列类型、缺失、主键候选。跨表字段名不一致/单位不同，先写字段映射表（写进 result 的 sources/change_records）。

### Step 2 构造编排配置并一键跑
把清洗规则、统计计划、绘图计划写进 config.json：
```json
{
  "clean_rules": {"missing": {"strategy": "flag_only"},
                  "deduplicate": {"keys": ["样品编号"]},
                  "convert": {"浓度": {"factor": 1000}}},
  "stats_plan": {"describe_columns": ["浓度"], "compare": {"column": "浓度", "group_column": "分组"}},
  "plot_plan": {"kind": "box", "y": "浓度", "group": "分组"}
}
```
执行：
```
python3 /skills/weekly-skill/scripts/sci_data.py pipeline <数据路径> <config.json> <输出目录>
```
输出目录得到：`clean/`、`stats/`、`plot/`、`pipeline_report.json`（含每步结果与执行顺序）。

**需要更细控制时**，分步调用（结果与 pipeline 一致）：
```
python3 /skills/weekly-skill/scripts/sci_data.py clean <数据> <rules.json> <out>
python3 /skills/weekly-skill/scripts/sci_data.py stats <cleaned.csv> <plan.json> <out>
python3 /skills/weekly-skill/scripts/sci_data.py plot  <cleaned.csv> <plan.json> <out>
```

### Step 3 逐段核对（每段完成后查一次）
1. **清洗段**：读 clean_report.json，动作数与规则一致；抽查换算值。
2. **统计段**：读 stats.json，确认检验方法符合分布与设计（脚本已自动选，模型负责读懂理由）；确认 p/df/效应量/CI 齐全。
3. **绘图段**：读 caption.txt，确认图与 stats 同源（图上分组、数值与统计一致）。
4. 任何一段不符，改对应配置重跑该段，不手改产物。

### Step 4 生成报告（数字回填）
- 报告正文的每个数字、每张表、每张图，都从 pipeline_report.json / stats.json / clean_report.json / caption.txt 回填，禁止手写数字。
- 报告写进 `/app/output/`，并附逐段日志与版本说明。

### Step 5 写 result.json 收尾
1. 按 output_contract 逐字段填 mapping.json（清洗表、统计结果、图、报告、字段映射、日志的路径与关键值）。
2. `python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json`
3. 把 cleaned.csv、stats.json、figure.*、report、config.json、日志复制到 `/app/output/`。
4. status/sources/uncertainty/change_records 如实写；部分完成就 status=partial 并说明缺哪段。

## 编排要点（防走偏）

- **依赖顺序**：清洗没做完不做统计；统计口径没定不画图；图没核不做报告。
- **中间产物命名**：`inspect.json`→`cleaned.csv`→`stats.json`→`figure.*`→`report.md`，路径写进 result 便于复核。
- **字段映射**：跨表字段名/单位不一致时，先映射再合并；映射表留存。
- **可回退**：每段输入输出文件都在工作目录，重跑某段不丢前段结果。

## 异常处理

| 情况 | 处置 |
|---|---|
| 空表/列缺失/类型不符 | inspect 即发现，status=partial 并说明，不硬算 |
| 除零/方差为零/样本不足 | 脚本返回 error，记录并跳过该统计，其余段照常 |
| 编码错误/数据库连接失败 | 记录失败原因，保留已完成的段 |
| 权限不足/文件损坏 | 报告可用的产物与缺失项，不伪造 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/sci_data.py pipeline <数据> <config.json> <输出目录>   # 一键五段
python3 /skills/weekly-skill/scripts/sci_data.py inspect <数据>
python3 /skills/weekly-skill/scripts/sci_data.py clean <数据> <rules.json> <out>
python3 /skills/weekly-skill/scripts/sci_data.py stats <数据> <plan.json> <out>
python3 /skills/weekly-skill/scripts/sci_data.py plot <数据> <plan.json> <out>
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
```
依赖 pandas/numpy/scipy/matplotlib（运行时已预装）。
