---
name: ppt-generation-editing
description: 学术 PPT 生成与编辑 Skill：从论文正文/结果段落/提纲生成页面骨架，支持压缩/扩写/换受众/换语言地编辑页面内容，插入图表，多轮迭代可回溯，模板与导出渲染约束下成稿。生成/编辑/校验由确定性脚本 /skills/weekly-skill/scripts/deck_tool.py 完成，模型负责内容取舍、页序规划、逐轮 diff 记录，不手写 pptx、不凭空造图表。
---

# 学术 PPT 生成与编辑 Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：论文正文/结果段落/提纲 + 图表 + 目标受众/时长/页数 + 模板（可选）+ 编辑指令。
输出：可打开可编辑的 pptx + 渲染 PDF + 逐轮修改记录 + result.json。

**不处理**：论文精读与综述、科研绘图算法、文字润色、PPT 软件开发。聚焦学术页面生成、内容编辑、图表插入与演示稿迭代。

## 硬规则

1. **内容取舍而非搬段落**：每页一个主张，要点是短语不是整段；关键数字从源材料抄，不按印象取整。
2. **图表不凭空造**：用论文里的真实图/表，能重绘就标"重绘自 Fig N"，只能引用就引用原图，编号与正文引用一致。
3. **多轮可回溯**：每轮改了什么、为什么改，写进 change_records；改坏可回退到上一版。
4. **模板与渲染约束**：继承母版/版式；导出 PDF 页数一致、文字不溢出、图片不裁。
5. 先读 `/input/case.json`（case_id、output_contract）与 `task.md`，`ls` 定位材料。
6. **逐字证据（save by value）**：result.json 每个字段值 = 脚本输出的原始值，禁止改写/重算/手写；写"已完成"不等于完成。

## 工作流

### Step 0 读任务与契约
读 case.json + task.md；定位实际输入（以 `/input` 实际内容为准）：`material.json`（素材/论文段落）、`artifacts/slide-workorder.json`（页序与内容工单）、`target-template.pptx`（目标母版/版式模板）、`starting-deck.pptx`（要求在其上编辑/适配时的起始稿）。生成/编辑必须以实际文件为准，不按文件名猜测。

### Step 1 规划页面骨架
- 提取主线：问题→方法→结果→结论，每页定叙事角色（开场/背景/方法/结果/讨论/结论）。
- 单页信息密度：≤6 要点、每点≤15 词；数字只来自源材料原文，标注来源位置。

### Step 2 生成整稿
写 spec.json 并构建（复用模板时传 template 字段）：
```json
{"template": "<模板.pptx 可选>",
 "slides": [{"layout": "Title Slide", "title": "...", "notes": "..."},
            {"layout": "Title and Content", "title": "Results", "bullets": ["..."], "evidence": {"source": "paper.pdf", "location": "Fig 3"}}]}
```
```
python3 /skills/weekly-skill/scripts/deck_tool.py build <spec.json> <输出目录>
```
产出 output.pptx + PDF + evidence_map.json。

### Step 3 编辑迭代
按编辑指令写 edit spec（改标题/正文、加页、删页）：
```json
{"edits": [{"slide": 1, "title": "新标题", "bullets": ["改后的要点"], "notes": "新备注"}],
 "add_slides": [{"layout": "Title and Content", "title": "...", "bullets": ["..."]}],
 "remove_slides": [3]}
```
```
python3 /skills/weekly-skill/scripts/deck_tool.py edit <edit.json> <上一版.pptx> <新输出目录>
```
每轮存独立目录（v1/、v2/…），写 change_records 说明改了什么、为什么。

### Step 4 图表插入与编号
- 图表来源：论文里的 Fig/Table（用 pdf_extract.py 的 captions.json 定位编号与页）。
- 决定重绘还是引用原图：有数据能重绘则重绘（注明"重绘自 Fig N"）；只能引用则插入原图并保留图注、编号、单位。
- 图上编号与正文引用逐页核对，杜绝"讲到第三页引用不存在的图"。

### Step 5 校验与收尾
1. `python3 /skills/weekly-skill/scripts/deck_tool.py check <deck.pptx> <校验目录>` → 渲染 PDF、核对页数，并看 check_report.json 的 `pdf_fonts`（字体内嵌/Type3）。
2. 打开 PDF 抽查文字溢出、图片裁切、字体替换。
3. 按 output_contract 填 mapping.json。本题契约（已确认）为字段列表 `["case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"]`，填法：
   ```json
   {"status": "completed",
    "editable_source": "presentation.pptx",
    "export_artifact": "presentation.pdf",
    "content_map": [{"slide": 1, "role": "开场", "source": "paper.pdf Sec1"}],
    "compliance_checks": {"page_count_match": true, "pdf_fonts": "embedded"},
    "exceptions": []}
   ```
   `editable_source` 指最终可编辑 pptx 的文件名、`export_artifact` 指渲染 PDF 的文件名，两值都必须是 `/app/output` 里真实存在的文件；`content_map`/`compliance_checks`/`exceptions` 取自 deck_tool.py 的 evidence_map.json 与 check_report.json，逐字回填。
4. `python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json`。
5. status/sources/uncertainty/change_records 如实写；注明交付版本（vN）。

## 编辑与迭代要点

- 压缩：删冗余要点、合并同主题页，保主张不删数据。
- 扩写：加支撑证据页，仍控制单页密度。
- 换受众（导师/评审/同行）：调术语深浅与侧重点，术语/符号与论文一致。
- 换语言：术语用论文原文的对应写法，不机翻臆造。
- 回退：保留每版 pptx + edit.json，可随时回到上一版重改。

## 异常处理

| 情况 | 处置 |
|---|---|
| 论文缺图/图为位图无法取数 | 引用原图并注明；不塞假曲线 |
| 模板槽位不足 | 用最接近版式并记录 |
| 字体缺失 | 保留主题字体，渲染回退时 uncertainty 写明 |
| 页数超限 | 合并/拆分页并记录 |
| 导出失败 | 保留 pptx，status 说明 PDF 未生成 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/pdf_extract.py <paper.pdf> <输出目录>   # 文本/图表注/章节（P1 也可用）
python3 /skills/weekly-skill/scripts/deck_tool.py build <spec.json> <输出目录>
python3 /skills/weekly-skill/scripts/deck_tool.py edit <edit.json> <上一版.pptx> <新目录>
python3 /skills/weekly-skill/scripts/deck_tool.py info <deck.pptx>
python3 /skills/weekly-skill/scripts/deck_tool.py check <deck.pptx> <校验目录>
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
```
依赖 python-pptx（缺失时 pip install python-pptx）、LibreOffice(soffice)。
