---
name: ppt-template-adaptation
description: 学术 PPT 模板与格式适配 Skill：把内容真实套进指定模板的母版/版式/占位符，保留主题字体与主题色，处理长标题、多图并排、跨页一致，渲染 PDF 校验一致性。构建/编辑/校验全部由确定性脚本 /skills/weekly-skill/scripts/deck_tool.py 完成，模型负责读模板结构、映射内容到版式、核对渲染结果，不手写 pptx、不覆盖母版。
---

# 学术 PPT 模板与格式适配 Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：指定模板（.pptx，含母版/版式/占位符）或需适配的起始稿 + 内容 + 版式约束（栏宽、字号层级、页数上限、字体/配色要求）。
输出：套用模板的可编辑 pptx + 渲染 PDF + 逐页偏差记录 + result.json。

**不处理**：论文精读、科研绘图算法、文字润色。只做「内容 → 指定模板」的版式适配与渲染一致性。

## 硬规则

1. **真实继承母版与版式**：用模板的 slide_layouts 建页、填充占位符，不另起文本框覆盖母版、不新建空白母版。
2. **保留主题字体与主题色**：除非任务明确要求，否则不覆盖模板主题（脚本默认继承主题；只有 spec.style 显式指定时才覆盖）。
3. **不靠压字号硬塞**：控制要点数（单页≤6）、正文字符量，超长自动降字号但不低于最小字号，仍放不下就拆页。
4. **整册一致**：页脚、页码、标题位置、留白、字号层级全册统一；改一页不动母版和其余页。
5. **导出必校验**：pptx 必须能渲染成 PDF，且页数一致、文字不溢出、图片不丢。
6. 先读 `/input/case.json`（case_id、output_contract）与 `task.md`，`ls` 定位模板与材料。
7. **逐字证据（save by value）**：result.json 每个字段值 = 脚本输出的原始值，禁止改写/重算/手写；写"已完成"不等于完成。

## 工作流

### Step 0 读任务与契约，盘点模板
- 读 case.json + task.md；`ls /input /app/work` 找到模板 .pptx（或起始稿）与内容材料。
- 用脚本看模板结构：
```
python3 /skills/weekly-skill/scripts/deck_tool.py info <模板.pptx>
```
输出：版式列表（index+name）、母版、占位符类型、页面尺寸。据此知道有哪些版式可用、标题/正文占位符在哪个 idx。

### Step 1 版式映射
把每页内容映射到模板版式：封面→Title Slide、章节→Section Header、正文→Title and Content、对比→Two Content。**用 info 的真实版式名匹配**，不要假设模板有某个版式；缺版式时用最接近的版式并在 result 说明。

### Step 2 字体与配色
- 先看模板主题（info 或打开 pptx 看 theme）：主字体、标题/正文字体、主题色、强调色。
- spec.style 里 **不写 font_name/accent = 继承主题**；任务明确要求某字体/配色时才写，并记录在 change_records。

### Step 3 构建
把每页内容写成 spec.json（layout 用 Step 1 的版式名）：
```json
{"template": "<模板路径>",
 "style": {"title_size": 24, "body_size": 14},
 "slides": [{"layout": "Title Slide", "title": "...", "notes": "..."},
            {"layout": "Title and Content", "title": "...", "bullets": ["..."]}]}
```
执行：
```
python3 /skills/weekly-skill/scripts/deck_tool.py build <spec.json> <输出目录>
```
产出 output.pptx + 渲染 PDF + evidence_map.json + build_report.json。

### Step 4 逐页校验（必查）
1. `build_report.json` 的 render_status 是否 pdf_rendered；再跑 `python3 /skills/weekly-skill/scripts/deck_tool.py check <deck.pptx> <校验目录>`，看 `page_count_match` 与 `pdf_fonts`（字体是否内嵌、有无 Type3）。
2. 用 `info` 核对每页 layout 名与占位符，确认确实继承模板母版（不是默认母版）。
3. 打开 PDF（或 pdftoppm 转 PNG 查看）抽查：标题/正文无溢出、字体未替换、图片未变形、页脚页码一致。
4. 长标题/多图/跨页不一致→改 spec 重跑（拆页或换版式），不手改生成文件。

### Step 5 写 result.json 收尾
1. 按 output_contract 逐字段填 mapping.json。P 系列契约（已确认 P2，P3 同族）为字段列表 `["case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"]`，填法：
   ```json
   {"status": "completed",
    "editable_source": "output.pptx",
    "export_artifact": "output.pdf",
    "content_map": [{"slide": 1, "layout": "标题和内容", "source": "Sec1"}],
    "compliance_checks": {"page_count_match": true, "pdf_fonts": "embedded"},
    "exceptions": []}
   ```
   `editable_source`=最终可编辑 pptx 文件名、`export_artifact`=渲染 PDF 文件名，两值必须真实存在于 `/app/output`；`content_map` 写逐页版式映射、`compliance_checks` 取 check_report.json、`exceptions` 写版式缺失/字体替换等偏差，逐字回填。若 case.json 的 output_contract 字段名不同，以 case.json 为准。
2. `python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json`
3. 复制 output.pptx、output.pdf、evidence_map.json、build_report.json 到 /app/output/。
4. status/sources/uncertainty/change_records 如实写（哪些版式缺失、哪些字体被替换、哪些页数超限）。

## 版式约束与批量一致性要点

- 长标题：截断到版式标题占位符可容纳长度，完整标题写进备注。
- 多图并排：按容器等比缩放/裁切，保留坐标轴与图例可读性；矢量图与位图混排时统一编号。
- 批量一致性：同一版式全册用同一字号层级；页脚/页码用母版自带占位符，不逐页手加。
- 溢出判断：优先靠渲染 PDF 人工/视觉核对；脚本的自动降字号是兜底，不是替代核对。

## 异常处理

| 情况 | 处置 |
|---|---|
| 模板缺版式/占位符 | 用最接近版式，result 记录替代方案 |
| 字体缺失 | 保留主题字体名；渲染若回退，uncertainty 写明 |
| 图片源失效 | 跳过该图并记录，不塞占位假图 |
| 导出失败 | 保留 pptx，status 说明 PDF 未生成 |
| 页数超限 | 合并/拆分页并记录，不硬塞 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/deck_tool.py info <模板.pptx>
python3 /skills/weekly-skill/scripts/deck_tool.py build <spec.json> <输出目录>
python3 /skills/weekly-skill/scripts/deck_tool.py edit  <spec.json> <起始稿.pptx> <输出目录>
python3 /skills/weekly-skill/scripts/deck_tool.py check <deck.pptx> <输出目录>
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
```
依赖 python-pptx（缺失时 pip install python-pptx）、LibreOffice(soffice) 渲染。
