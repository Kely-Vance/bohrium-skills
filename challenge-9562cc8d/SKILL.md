---
name: research-data-viz
description: 科研数据可视化 Skill：把 CSV/SQLite 科研数据做成可投稿图件。按「数据口径确认→图表选型→编码标注→发表级导出→逐元素校验」流程执行，绘图与检查全部由确定性脚本 /skills/weekly-skill/scripts/sci_data.py 完成，模型只负责按任务组织图件、写图注与如实报告，不手写绘图代码、不凭印象编数值。
---

# 科研数据可视化 Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：一份科研数据（CSV / SQLite / JSON）＋ 任务说明（要画什么、给谁看、什么格式）。
输出：可投稿的图件（SVG + 300dpi PNG + 内嵌字体 PDF）、图注、绘图代码与规则记录、result.json。

**不处理**：实验设计、统计方法创新、论文写作、图像后期美化。只做「数据 → 可核验图件」。

## 硬规则（违背直接丢分）

1. **图上的每个数值必须来自脚本对真实文件的计算结果**。禁止编造数值、禁止按印象取整、禁止把示意图当数据图。
2. **先读 `/input/case.json`**，取 `case_id` 和 `output_contract` 的字段名；`result.json` 必须逐字段填满，并保留 `case_id`。
3. **save by value**：把脚本输出的实测数值、图注原文、文件相对路径复制进 result.json，不要只写一句"已生成图"。
4. **测不到就如实写**。没跑过的检查、没验证过的兼容性，一律写"未验证"，绝不声称做过。
5. 图表由 `/skills/weekly-skill/scripts/sci_data.py` 生成（确定性、可重跑），不要自己重写 matplotlib 代码（易出错且不可复现）。

## 工作流（按顺序执行）

### Step 0 读任务与契约
- 读 `/input/case.json`：记下 `case_id`、`output_contract` 的全部字段名、材料路径。
- 读 `task.md`：目标图件、受众、格式要求、栏宽/分辨率等约束。
- 材料一般在 `/input` 或 `/app/work`；先 `ls` 确认实际文件，不要假设文件名。

### Step 1 定位与检查数据
```
python3 /skills/weekly-skill/scripts/sci_data.py inspect <数据路径>
```
输出每列 dtype、缺失数、唯一值数、min/max/mean/std。据此判断：哪些列连续、哪些分类、有无缺失/异常/重复。

### Step 2 读数据字典
材料里若有数据字典（字段语义、单位、编码含义），逐列确认。没有字典时，用列名 + inspect 结果判断，**在 result.json 里写明你对字段语义的推断及其不确定项**。

### Step 3 图表选型（先选型，再画）
按「分析目的 × 数据类型」用下表决定每张图的 `kind`，并把理由写进图注/result：

| 分析目的 | 数据结构 | 推荐 kind | 理由 | 避免 |
|---|---|---|---|---|
| 分布 | 1 个连续变量 | hist | 显示分布形状与离群 | 饼图 |
| 分布 | 1 个分类变量 | bar（计数） | 长度比角度易读 | 饼图 |
| 比较 | 分类×连续，组数≤8，要看分布 | box | 显示中位数/IQR/离群点 | 光柱(掩盖分布) |
| 比较 | 分类×连续，只比均值且组数少 | bar + error_bar | 直接比均值，误差线给波动 | 无误差线的柱 |
| 相关 | 2 个连续变量 | scatter | 每对观测点都可核对 | 折线（未排序） |
| 趋势 | 有序/时间×连续 | line | 显示随顺序的变化 | 并列柱 |
| 构成 | 分类占比，类≤5，总和有意义 | bar（堆叠或百分比） | 占比可读 | 饼图(类>5) |

- 饼图仅当「各部分之和=整体、类≤5」时考虑；比较、趋势、相关一律不用饼图。
- 时间序列用 line，x 必须按时间排序；无序分类不要用 line。
- 组数>8 时不要硬塞进一张图，用分面或换箱线/小提琴图。

### Step 4 必要时清洗（口径先于成图）
若 inspect 发现会影响结论的缺失/异常/重复，先跑清洗并把规则写进 result：
```
python3 /skills/weekly-skill/scripts/sci_data.py clean <数据路径> <rules.json> <输出目录>
```
`rules.json` 示例见 examples/。缺失是"未检测"还是"0"还是"真缺失"，必须先查数据字典再决定处理方式，**不能静默丢弃**。

### Step 5 出图
把选型结果写成 `plan.json`，交给脚本：
```
python3 /skills/weekly-skill/scripts/sci_data.py plot <数据路径> <plan.json> <输出目录>
```
`plan.json` 关键字段：
- `kind`：hist / bar / box / scatter / line（先按 Step 3 明确指定，别依赖 auto）
- `x`、`y`、`group`：列名
- `error_bar`：`sd` / `sem` / `ci95` / `none`（柱状图必须给含义）
- `sig_annotate`：`true`(默认) / `false`——无 group 柱状图且组数 2–4 时，脚本自动做两组/事后比较并在柱上方标显著性星号（*** p<0.001、** p<0.01、* p<0.05、ns），检验复用 sci_data 的 compare_two/compare_multi 口径，图注写明比较对与星号
- `log_x` / `log_y`：只有跨数量级时才 true，并注明"对数轴"
- `title`：简短标题
脚本产出 `figure.svg`、`figure.png`(300dpi)、`figure.pdf`(字体已内嵌)、`caption.txt`，并返回 `cjk_font`（中文字体是否已加载）。

### Step 6 逐元素校验（画完必须自查）
1. `ls <输出目录>` 确认 SVG/PNG/PDF 都在，PNG 用脚本返回的路径核对确实生成。
2. 重读 `caption.txt`，检查：单位、图例、误差线含义（SD/SEM/CI）、n、面板编号是否齐全。
3. 用 `inspect` 的原始值与图对应抽查：一个柱高/散点位置是否等于源数据数值。
4. 发现问题就改 plan.json 重跑，不要手改生成图。

### Step 7 写 result.json 并收尾
1. 把 `output_contract` 的每个字段填好值，写进 `mapping.json`（字段名必须与 contract 完全一致）。
2. 运行：
```
python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json
```
3. 把图件（SVG/PNG/PDF）、caption、plot 脚本、rules/plan 复制到 `/app/output/` 对应位置。
4. 在 result 的 `status`/`sources`/`uncertainty`/`change_records` 里如实写：数据来源、每步改动、不确定项、失败项。

## 编码与标注规则（写进图注）

- 位置/长度编码定量；颜色编码分类（≤8 类）或顺序量；**不要用面积/角度编码定量**（会夸大差异）。
- 柱状图 y 轴从 0 开始；对数轴显式标注"log scale"；双轴仅在量纲差异大且必须同图时用，并标清左右轴各自含义。
- 轴标目带单位；图例标签=数据中的真实类别名；误差线写清是 SD / SEM / 95%CI；有显著性时标检验方法与 p 值；图注要能脱离正文独立读懂。
- 色盲友好：脚本使用 Tableau 系配色；打印灰度不可辨时用线型/标记区分，别只靠颜色。

## 发表级导出规格

- 矢量 SVG + 300dpi PNG + 内嵌字体 PDF 三件套（脚本已做）。
- 画布尺寸按任务要求的栏宽：单栏约 89mm、双栏约 183mm；脚本默认 6.5×4.5in，可按 `figsize` 调整（需要时在 plan.json 传 `figsize:[w,h]`）。
- 中文字体：脚本启动时自动检测并加载可用 CJK 字体（返回 `cjk_font`）；若为 None 且图含中文，要在 uncertainty 里写明"当前环境无中文字体，中文可能显示为方框"。

## 异常处理

| 情况 | 处置 |
|---|---|
| 数据文件找不到 | ls 确认实际路径；确实缺失→status=partial，写明缺什么 |
| 列名与任务不符 | 用 inspect 的真实列名，不要脑补；不确定→uncertainty 说明 |
| 缺失/异常/重复 | 先查数据字典再定规则；无法判断→保留原值并 flag，不静默删 |
| 类别过多 | 分面 / 箱线 / 只展示前 N 类并注明 |
| 字体缺失/中文乱码 | 用脚本返回的 cjk_font 判断；无字体→如实写 uncertainty |
| 导出失败 | 换 SVG/PNG 至少保留可用的一份，status 写明哪份失败 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/sci_data.py inspect <数据>                # 结构与质量总览
python3 /skills/weekly-skill/scripts/sci_data.py clean <数据> <rules.json> <out>  # 清洗+报告
python3 /skills/weekly-skill/scripts/sci_data.py plot  <数据> <plan.json> <out>   # 出图+图注
python3 /skills/weekly-skill/scripts/sci_data.py stats <数据> <plan.json> <out>   # 描述/比较/相关（供统计题用）
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
```
依赖：pandas、numpy、scipy、matplotlib（运行时 scientific-python 已预装）。
