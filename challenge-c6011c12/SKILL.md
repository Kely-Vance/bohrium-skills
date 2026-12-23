---
name: figure-series-style-unify
description: 科研系列图素材与风格统一 Skill：指导调用 DeepSeek Harness 生图工具 image_generate（支持 referenceImages 参考图编辑），按给定 SVG 图稿、style.json 样式、assets_map.json 素材映射与素材 SVG，统一系列图的对象画法、图标、配色与字体，产出可编辑 SVG + PNG 预览 + 可复用素材映射与样式配置。科学内容、版面朝向与节点数由输入为准，样式与一致性校验由确定性脚本 /skills/weekly-skill/scripts/check_style.py 完成，模型负责读素材、建映射、构造提示词、逐图生成与核对。
---

# 科研绘图｜系列图素材与风格统一 Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：一组已有或待增补图稿 + 对象说明 + 可用素材 + 参考图/样式要求。
输出：风格统一后的系列图（可编辑 SVG + PNG 预览）+ 可复用素材映射与样式配置 + result.json。

**不处理**：自行创造科学内容、追求"顶刊风格"或"去 AI 味"。只做「已有素材与参考样式 → 统一系列图 + 可复用规则」。

## 硬规则

1. **科学内容以输入为准**：每张图的科学含义、对象、素材、参考视觉要求由输入明确给出，不自行增删对象、不改节点数、不改版面朝向。
2. **样式规则先抽取再复用**：从参考图抽出的配色(hex)、字体、对象画法、图标风格写成一份样式配置，所有图共用同一份；新增/替换图沿用同一份，不重抽。
3. **素材映射显式**：哪个素材用于哪个对象/位置，逐条写进配置，不用时也不丢。
4. **每图生成都带"保留约束"**：提示词里显式写"保持科学内容、版面朝向、节点数量不变，只统一画法/配色/字体"。
5. **生成后必校验**：用 check_style.py 核对配色/字体一致、节点数未被改动；发现不一致就重生成。
6. **样式硬底线**：统一后的配色 ≤5 个色相且色盲可辨（禁 rainbow、禁浅灰如 #999/#ccc）、正文标签字号 ≥12pt、四周留白 ≥15% 版面、文字与图形不重叠；产出优先可编辑 SVG。
7. **逐字证据（save by value）**：result.json 每个字段值 = 脚本输出的原始值，禁止改写/重算/四舍五入/手写；写"已完成"不等于完成。
8. 先读 `/input/case.json`（case_id、output_contract）与 `task.md`，`ls` 定位图稿与素材。

## 工作流

### Step 0 定位生图工具
读 `/app/environment/resources.yaml`（或运行时提示的资源清单）确认图像生成工具的确切名字与参数。官方 DeepSeek Harness 生图工具名是 **`image_generate`**（`@deepseek-ai/dsh-tool-image-generation`）：
- 生成：`image_generate` 传入完整风格提示词（尺寸/画法/配色/字体）；
- 编辑/统一：`image_generate` 带 `referenceImages`（1–5 张参考图）——把待统一的图稿和素材 SVG 作为参考图传入，模型按样式规则编辑，保留原图内容与版面。
- **模型选择（按图内文字语言路由）**：若 toolschema 提供 `model`（或 `model_name`/`backend`）参数，按系列图的文字语言选：
  - 图内文字**含中文**（中文或中英双语标签）→ 优先 **Seedream**（中文字体最强、排版最稳）；
  - 图内文字**纯英文 / 公式 / 科学符号** → 优先 **Nano Banana**（Gemini 图像模型，参考图编辑与内容保留、文字渲染最强）；
  - 备选 GPT Image。参数名与可选值以 resources.yaml 的 toolschema 为准，不要臆造参数名；若工具不支持模型选择，直接用默认模型。
若 resources.yaml 里的工具名与 `image_generate` 不同，以 resources.yaml 为准；若环境确实未提供生图工具，如实报告 status=partial 并说明，不虚构生成结果。

### Step 1 盘点输入（以 /input 实际文件为准）
读 case.json + task.md + `ls` 定位。真实输入常为：
- `inputs/series/series_a.svg`、`series_b.svg`（部分案例还有 `series_c.svg`）：待统一的系列图稿；
- `inputs/series/style.json`：参考样式（配色 hex、字体、对象画法、图标风格）；
- `inputs/series/assets_map.json`：素材 → 对象/位置的对应关系（部分案例）；
- `inputs/series/terms.csv`：术语/标签对照（部分案例）；
- 素材 SVG（如 `sample_tube.svg`、`incubator.svg`、`plate_reader.svg`）：可复用的对象素材。
记录每张图的版面朝向与节点/对象数量（作为保留基线）；style.json 若已给，直接采用，不必重新"猜"样式。

### Step 2 抽取/采用样式规则（写进 style_config.json）
若输入有 `style.json`，直接采用其配色/字体/画法/图标要求写进 style_config.json（不另造）。否则从参考图抽取：
- **配色**：主色/强调色/辅助色的 hex 值（check_style.py 可自动从 SVG 提取）；≤5 色相、色盲可辨、禁 rainbow/浅灰。
- **字体**：字族与字号层级；正文标签 ≥12pt。
- **对象画法**：同类对象的形状/描边/填充约定（如"酶用圆角矩形、箭头用实线三角"）。
- **图标风格**：图标线宽、端点、配色。

### Step 3 建立素材映射（写进 style_config.json 并单独落盘 asset_map.json）
若输入有 `assets_map.json`，直接采用其素材 → 对象/位置对应关系；否则逐条记录 asset → target。两条都要满足：
- 案例指定对象与可用素材**一一对应**、数量要求准确落实；
- 素材映射单独存一份可复用的 `asset_map.json`（asset/目标/数量/来源），新增或替换图稿时继续沿用，不用时也不丢。
`terms.csv` 若存在，按其术语/标签对照统一图中文字，不擅自改译。

### Step 4 逐图统一（image_generate 带参考图）
每张图用同一结构调用 `image_generate`，把素材映射**逐字写进提示词正文**（不只靠参考图）：
1. 提示词 = ①图稿科学内容（照输入，不改编）+ ②样式块（Step 2 配色/字体/画法/图标，逐字引用）+ ③**逐条素材映射**（Step 3 的 asset→对象/位置/数量，写成"把 XX 对象画成/替换为素材 sample_tube.svg 的画法，共 3 个"这类显式指令）+ ④保留约束「保持版面朝向、节点/对象数量与内容不变，仅统一画法、配色与字体，替换对象时沿用素材的画法」；
2. `referenceImages` = 该张待统一的 SVG（或渲染出的 PNG）+ 需要的素材 SVG（让模型按参考图编辑而非凭空重画；素材图在提示词正文里点名对应到哪个对象）；
3. 输出 PNG 预览到工作目录；可编辑 SVG 用确定性脚本对 SVG 源文件做同款样式替换（图像模型不产出可编辑矢量）：
   ```
   python3 /skills/weekly-skill/scripts/unify_svg.py <style_config.json> <输出目录> <svg1> [svg2 ...]
   ```
   该脚本只改 fill/stroke 颜色（映射到 style_config 的 palette）、字体、字号下限与线宽下限，保留全部元素、位置与文字内容。**PNG（素材替换后的视觉稿）与 SVG（可编辑矢量稿）都交付**，并在 result.json 里注明哪份是视觉稿、哪份是可编辑稿，不混为一谈。
生成后立即按 Step 5 校验（节点数/配色/字体）。

### Step 5 校验与修正
```
python3 /skills/weekly-skill/scripts/check_style.py <config.json> <校验目录>
```
config.json 列出每张生成图（path）与可选原图（original）、期望配色/字体。脚本产出 style_report.json：
- common_colors / common_fonts：全系列共有配色/字体（应为你的样式规则）；
- figures_with_node_count_change：节点数被改动的图（应为空）；
- palette_match / palette_missing：期望配色是否齐全。
有缺失/节点数被改 → 回到 Step 4 重生成该图。

### Step 6 写 result.json 收尾
1. 按 output_contract 逐字段填 mapping.json（各图 SVG/PNG 路径、style_config.json、asset_map.json、style_report.json）。
2. `python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json`
3. 复制全部 SVG、PNG、style_config.json、asset_map.json、style_report.json 到 /app/output/。
4. status/sources/uncertainty/change_records 如实写。

## 可复用产物模板

`style_config.json`（全系列共用样式规则）：
```json
{
  "style_rules": {"palette": ["#1f77b4", "#d62728"], "font": "Arial",
                  "object_conventions": "…", "icon_style": "…"},
  "terms": {"Sample Tube": "样品管", "Enzyme": "酶"},
  "preserve": ["scientific_content", "layout_orientation", "node_counts"]
}
```
`terms` 可选：来自 `terms.csv`（若提供），`unify_svg.py` 会按此对 `<text>/<tspan>` 文本做确定性替换，保证 SVG 可编辑稿的术语也一致。

`asset_map.json`（素材 → 对象/位置，单独落盘、可复用）：
```json
[{"asset": "sample_tube.svg", "target": "样品管", "count": 3, "source": "assets_map.json"},
 {"asset": "plate_reader.svg", "target": "读板机", "count": 1, "source": "assets_map.json"}]
```

## 异常处理

| 情况 | 处置 |
|---|---|
| 生图工具缺失 | status=partial，说明，不虚构 |
| 素材与对象对不上 | 按输入的映射为准，不自行配 |
| 生成图节点数被改 | check_style 报出，重生成该图 |
| 配色/字体不一致 | 从样式配置重抽并统一重生成 |
| SVG 无法解析 | check_style 如实报 parse_error，回到 Step 4 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/unify_svg.py <style_config.json> <输出目录> <svg1> [svg2 ...]
python3 /skills/weekly-skill/scripts/check_style.py <config.json> <校验目录>
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
```
依赖：Python 标准库 + PIL/numpy（运行时 scientific-python 自带）。
