---
name: figure-text-correction
description: 科研绘图文字修正与中英双语排版 Skill：指导调用生图模型，按给定正确文字或中英对照表修正标签、完成排版，保留原图形与逻辑关系。目标文字、对照表与语言版本由输入给定，替换映射与语言/文字核对由确定性脚本 /skills/weekly-skill/scripts/check_labels.py 完成，模型负责建映射、构造提示词、逐标签生成与核对，不擅自翻译、不删科学限定语、不改未要求的语言。
---

# 科研绘图｜文字修正与中英双语排版 Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：原图 + 目标标签及其位置/对象说明 + 准确替换文字或中英对照表 + 字体与语言版本要求。
输出：更新文字后的图片（对应要求语言版本）+ 标签核对结果 + result.json。

**不处理**：自行决定科学术语翻译、为缩短文字擅自删科学限定语、把要求保持英文的图改成中文。只做「给定正确文字 → 准确替换 + 排版」。

## 硬规则

1. **只改目标文字**：除目标标签外，图形结构、颜色、指示关系一律不变。
2. **文字以输入为准**：替换文字/对照表是唯一事实来源，逐字照抄，不改拼写、不删限定语、不增未要求语言。
3. **语言版本严格**：输出严格符合案例要求（中文/英文/双语），不因任务提示词语言而擅自改版本。
4. **排版不遮挡**：换行、字号、位置、间距合理，长标签按语义换行，不重叠、不遮挡关键图形；正文标签字号 ≥12pt（与原标签层级一致，空间不够就扩文本框而非缩小到不可读）。
5. **生成后必核对**：用 check_labels.py 逐标签核对文字与语言版本；发现不符就重生成。
6. **逐字证据（save by value）**：result.json 每个字段值 = 脚本输出的原始值，禁止改写/重算/手写；写"已完成"不等于完成。
7. 先读 `/input/case.json`（case_id、output_contract）与 `task.md`，`ls` 定位原图与对照表。

## 工作流

### Step 0 定位生图工具
读 `/app/environment/resources.yaml`（或运行时资源清单）确认图像生成工具名与参数。官方 DeepSeek Harness 生图工具名是 **`image_generate`**：局部文字修正用 `referenceImages`（1–5 张参考图）把 `original.png` 作为参考图传入，模型按指令只改文字、不动图形。若 resources.yaml 工具名不同以 resources.yaml 为准；无生图工具则如实报告 status=partial。
- **模型选择（按目标语言路由）**：若 toolschema 提供 `model`（或 `model_name`/`backend`）参数，按案例的目标语言选：
  - 目标输出**含中文**（中文或中英双语）→ 优先 **Seedream**（中文字体最强、排版最稳）；
  - 目标输出**纯英文 / 公式 / 科学符号** → 优先 **Nano Banana**（Gemini 图像模型，文字/符号/公式渲染最准）；
  - 备选 GPT Image。参数名与可选值以 resources.yaml 为准，不臆造参数名，不支持就退回默认。语言版本以 Step 1 记录的 `required_language` 为准，不因提示词语言而改。

### Step 1 盘点输入
读 case.json + task.md + `ls` 定位实际文件（以 /input 为准）：`original.png`（原图）、`task.md`、`font_rules.json`（字体/字号要求）、`capability_scope.json`（能力边界）、以及 R02 等案例的 `terms.json`（中英对照词表）。记录每个目标标签的「原文字 → 目标文字」与目标语言版本。

### Step 2 建替换映射（写 label_mapping.json）
逐标签写：
```json
{"required_language": "en",
 "labels": [{"id": "L1", "region": "左上", "expected": "Temperature (°C)"}]}
```
expected 一律从对照表逐字取；科学符号（°C、±、μ、subscript 等）保留。

### Step 3 生成修正图
用 `image_generate` 带 `referenceImages`（原图 `original.png`）做局部文字修正。统一提示词：
1. 明确"只改下列文字标签，其余图形/颜色/连线/箭头保持原样"；
2. 逐条列出「位置→新文字」（照 Step 2，不改编），并把新文字**用引号原文给出**，防止模型改写；
3. **符号与公式逐字保留**：°C 不写 C、kPa 不写 KPa、μg 不写 ug、±/×/→ 等运算符照抄；上下标（如 CO₂、cm⁻¹、m²）、希腊字母（α/β/μ/σ）、数学公式按正确排版渲染，不展平、不丢符号；
4. 排版要求：长标签换行、字号与原标签层级一致、不重叠不遮挡关键图形；
5. 语言版本要求（照任务，不增删语言）。

### Step 4 核对（必查）
```
python3 /skills/weekly-skill/scripts/check_labels.py <label_mapping.json> <核对目录> [--orig 原图 --gen 生成图]
```
写 mapping.json 时把生成图上的实际文字填入 `actual`。脚本产出 labels_check.json：
- 每标签 match（exact/contains/mismatch）、language、language_ok；
- 汇总 n_exact / n_mismatch / n_language_violation；
- 像素差异提示（非目标区域是否大幅改动，粗信号）。
有 mismatch 或语言不符 → 回到 Step 3 重生成该标签。

### Step 5 写 result.json 收尾
1. 按 output_contract 逐字段填 mapping.json（修正图路径、labels_check.json、语言版本）。
2. `python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json`
3. 复制修正图、labels_check.json 到 /app/output/。
4. status/sources/uncertainty/change_records 如实写。

## 排版要点（长标签/双语）

- 长标签：按语义换行（在单位或连接词处断），不硬截断；字号≥原标签层级，不放不下就扩文本框而不是缩小到不可读。
- 双语：中英对照表逐条对齐，两种语言同一标签并排或上下，用相同字号层级，符号单位共享。
- 单位写法：SI 规范（如 °C 不写 C、kPa 不写 KPa、μg 不写 ug），以对照表为准。
- 位置：标签紧邻对应对象，引线/箭头保持原指向。

## 异常处理

| 情况 | 处置 |
|---|---|
| 生图工具缺失 | status=partial，说明，不虚构 |
| 对照表缺某标签 | 不猜译，uncertainty 写明该标签未改 |
| 生成图文字仍错 | check_labels 报 mismatch，重生成 |
| 语言版本不符 | check_labels 报 language_ok=false，重生成 |
| 文字遮挡图形 | 视觉核对发现即重排版 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/check_labels.py <label_mapping.json> <核对目录>
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
```
依赖：Python 标准库 + PIL/numpy（运行时 scientific-python 自带）。
