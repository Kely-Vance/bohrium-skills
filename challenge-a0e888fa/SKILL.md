---
name: research-data-cleaning
description: 科研数据清洗与处理 Skill：按数据字典与清洗工单处理缺失值、异常值、重复记录、存储/编码故障与单位格式转换，生成字段级质量报告并保证报告数字与结果表一致。全部由确定性脚本 /skills/weekly-skill/scripts/sci_data.py 执行，模型负责把工单翻译成规则、逐字段核对、如实报告，不插补缺失/无效源值、不静默丢数据。
---

# 科研数据清洗与处理 Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：带故障的科研数据表（CSV/SQLite）+ 数据字典 + 清洗工单（workorder）+ 每字段单位/QC 规则。
输出：清洗后的表、字段级质量报告、规则表、原始快照记录、result.json。

**不处理**：统计建模与假设检验、图表美化、实验设计、论文写作。**不推断总体统计量、不插补缺失或无效的源值**（只标记、不填数）。

## 硬规则

1. **先读数据字典和清洗工单**。字典定义字段语义、单位、QC 上下限；工单定义要修哪些故障、怎么修。不读就动手=丢分。
2. **禁止插补**。缺失值和无效源值一律标记，不填均值/中位数/众数；"未检测""低于检出限""录入缺失""真值 0"要区分对待，不得混为一谈。
3. **不静默丢数据**。每删一行/改一格都写进报告，说明规则与影响行数。
4. **报告数字必须与结果表一致**。质量报告里的缺失率、异常条数、重复组数、转换记录，都从清洗后的表重新计算得出，禁止手写。
5. **留原始快照与规则**。原表路径、清洗规则、每步动作记录在案，可复跑、可逐字段核对。
6. **save by value**：脚本输出原样进 result.json，不写"已完成清洗"这种空话。

## 工作流

### Step 0 读任务与契约
- 读 `/input/case.json`（case_id、output_contract 字段名）和 `task.md`。
- 材料在 `/input` 或 `/app/work`，先 `ls` 找实际文件（数据表、字典、工单）。

### Step 1 读数据字典与工单（本 Skill 的核心）
- 字典：逐列记录字段语义、单位、合法范围（QC 上下限）、编码含义。
- 工单：列出每项待处理故障（例如"第 3 列编码为 GBK""-999 表示缺失""A 列单位从 mg/L 转 μg/mL""按样品编号去重"）。
- 若工单是结构化 JSON，直接映射到 rules.json 的对应键；若是文字，逐条翻译成规则，**先写出规则清单再执行**。

### Step 2 检查数据现状
```
python3 /skills/weekly-skill/scripts/sci_data.py inspect <数据路径>
```
得到每列 dtype、缺失数、唯一值、min/max/mean/std。与字典对照，确认列类型是否被读错（文本混数字、科学计数法、日期变文本）。

### Step 3 清洗
把工单翻译成 rules.json（字段见下），执行：
```
python3 /skills/weekly-skill/scripts/sci_data.py clean <数据路径> <rules.json> <输出目录>
```
输出 `cleaned.csv` + `clean_report.json`。读报告，逐项核对动作数与工单一致。

**rules.json 常用键**：
```json
{
  "sentinel_columns": ["列1"],              // 文本哨兵值("","na","-999","未检测"…)→NaN
  "numeric_sentinels": {"列A": [-999, 9999]}, // 数值哨兵→NaN（仅明确指定）
  "missing": {"strategy": "flag_only"},      // D1 一律 flag_only，不填值
  "outlier": {"method": "bounds", "action": "flag",
              "lower": {"列A": 0}, "upper": {"列A": 100}},  // 物理/QC上下限
  "deduplicate": {"keys": ["样品编号"], "keep": "first"},
  "convert": {"列A": {"factor": 1000, "to_type": "numeric"}}  // 单位换算+类型
}
```
异常判据优先用字典里的物理上下限（bounds），其次 IQR；**判定为异常先 flag 保留证据，除非工单明确要求剔除/盖帽**。

### Step 4 逐字段核对（洗后必查）
1. 读 `clean_report.json`，确认每个 action 与工单对应、无遗漏、无多余动作；若工单已翻译成规范化清单，跑 `python3 /skills/weekly-skill/scripts/verify_workorder.py <工单清单.json> <clean_report.json> <目录>` 自动列出漏做项。
2. 抽查：随机取 3–5 个值，对照原表与字典验证换算/标记正确。
3. 确认报告数字（缺失率、异常条数、重复组数）与 `cleaned.csv` 重算结果一致。

### Step 5 写 result.json 收尾
1. 按 output_contract 逐字段填 mapping.json（清洗表路径、规则表、报告、原始快照说明等）。
2. `python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json`
3. 把 cleaned.csv、clean_report.json、rules.json、inspect 结果复制到 `/app/output/`。
4. `status/sources/uncertainty/change_records` 如实写：数据来源、每步改动、不确定项（如某字段单位不明）、失败项。

## 五类处理的判断口径

| 问题 | 判定与处置 |
|---|---|
| 缺失值 | 先查字典区分「未检测/低于检出限/录入缺失/真值0」；未检测≠0，低于检出限保留"<LOD"信息，不填值 |
| 异常值 | 用物理上下限或 IQR；先 flag，工单要求才剔除/盖帽；写明依据 |
| 重复记录 | 按真实主键（样品编号/时间戳/受试者ID）识别；处理大小写/空格/单位写法不一致的近似重复；写明保留哪条及理由 |
| 格式转换 | 编码/分隔符/日期/数值文本混排/科学计数法；转换可逆或留映射表，不静默丢精度 |
| 单位换算 | 用字典给定的因子换算，保留映射记录；换算后报告与结果表一致 |

## 异常处理

| 情况 | 处置 |
|---|---|
| 空表/全列缺失 | status=partial，写明，不硬算 |
| 编码乱码 | inspect 已多编码尝试；仍乱码→如实写，标记该列 |
| 单位/QC 规则缺失 | 不猜，uncertainty 写明"单位不明，未换算" |
| 主键冲突 | 报告冲突行，工单未定保留规则时 flag 待人工确认 |
| 文件损坏/权限不足 | 记录失败原因，保留已完成的清洗产物 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/sci_data.py inspect <数据>
python3 /skills/weekly-skill/scripts/sci_data.py clean <数据> <rules.json> <输出目录>
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
python3 /skills/weekly-skill/scripts/verify_workorder.py <工单清单.json> <clean_report.json> <输出目录>
```
依赖 pandas/numpy/scipy/matplotlib（运行时已预装）。
