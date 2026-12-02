---
name: reading-parser-verify
description: >-
  Parse a scientific PDF into a verifiable structured result with a deterministic
  tool-verification loop: normalize per-page text/bbox blocks, reconstruct
  multi-column reading order, detect table regions (rows/columns/merged cells),
  round-trip-check extraction coverage vs original page text, and validate the
  final result.json schema + anchors. Stdlib-only scripts, each with --self-test.
  Use when the task is 文献文档解析 / PDF reading requiring evidence back to page
  and block region.
---

# 文献文档解析 Skill（红方·深度工具校验路线）

在蓝方"先提取、后结构化、逐条锚定、读不出如实标注"的纪律之上，红方增加一组
**确定性、纯 Python 标准库**的版式分析脚本，把"排得对 / 拆得清 / 核得回"中可
自动化的步骤固化下来，并加"提取完整性 vs 原文页码回查"的校验闭环。

## 适用条件 / 触发

- 输入：`/input/case.json` 与 `/input/task.md`；实际 PDF 在 `/input` 下或由
  `case.json` 指明路径。
- 适用：科研论文/报告 PDF 的多栏阅读顺序、页眉页脚剔除、表格区块、按页分块、
  章节/公式/图表定位，并要求回到原文页码/区块。
- 脚本是**版式假设生成器 + 校验器**，不是"即插即用的万能 PDF 解析器"。它们消费
  一个规范化的中间格式（见下），最终正确性由 Agent 用渲染页图核对。

## 运行时契约

- 工作目录 `/app/work`，最终结果 `/app/output/result.json`。
- `result.json` 保留精确 `case_id`，含 `output_contract` 全部字段 + `status`、
  `sources`、`uncertainty`、`change_records`。
- 平台工具（`pdf-text-tool` / `pdf-render-tool` / `ocr-tool` / `latex-compiler` /
  `font-discovery` 等）**不要硬编码 CLI**，先看其 `--help` 再调用。
- 预算 64 次请求 / 900 秒 / 16384 tokens；中间产物尽早落盘。

## 规范化中间格式：block JSONL

所有分析脚本共享一个"规范化版面块"输入，每行一个 JSON 对象：

```json
{"page": 1, "x0": 72.0, "y0": 100.0, "x1": 360.0, "y1": 114.0,
 "text": "1 Introduction", "kind": "text"}
```

- `page`：1-based 物理页码。
- `x0,y0,x1,y1`：PDF points，**左上角原点，y 向下增长**（若平台工具给的是左下角
  原点，先做 `y_top = page_height - y_bottom` 再喂给脚本）。
- `kind` 可选：`text | header | footer | caption | table_cell | equation`。

## 执行流程（工具校验闭环）

1. **读边界**：读 `/input/case.json` + `/input/task.md`，确认 `case_id`、
   `output_contract`、材料路径、证据范围。
2. **抽文本层**：`pdf-text-tool` 逐页抽取文本+坐标。无文本层 → `pdf-render-tool`
   渲染 + `ocr-tool`；`document.ocr_used=true` 并全程标低置信。
3. **规范化**（可自动化）：
   ```bash
   python3 "/skills/weekly-skill/scripts/layout_normalize.py" \
       raw_dump.jsonl /app/work/blocks.jsonl --page-width <W> --page-height <H>
   ```
   `raw_dump.jsonl` 由 Agent 把平台工具输出映射为上述 block JSONL（含坐标原点换算）。
4. **阅读顺序**（可自动化）：
   ```bash
   python3 "/skills/weekly-skill/scripts/reading_order.py" \
       /app/work/blocks.jsonl /app/work/reading_order.json --page-height <H>
   ```
   输出每页 `columns`（栏区间）、`header`/`footer`、`body_ordered`（跨栏块优先、
   同带内左→右）。**这是假设**：对任何 `span/column` 存疑的块，用 `pdf-render-tool`
   渲染该页核对后再写进结果。
5. **表格检测**（可自动化）：
   ```bash
   python3 "/skills/weekly-skill/scripts/table_detect.py" \
       /app/work/blocks.jsonl /app/work/tables.json --page-height <H>
   ```
   输出 `tables[]`（page、bbox、columns、rows、caption、merged_cells、confidence）。
   整页几乎都是表格时加 `--whole-page`。合并单元格与单元格归属仍需视觉核对。
6. **结构化**：标题/作者/单位/摘要/章节层级/段落/图注/公式/参考文献/脚注。
   公式保留 `text`（原文字面，含上下标写法）与 `latex`（还原，如 `E=mc^{2}`、
   `\lambda=\frac{h}{mv}`），并给公式编号。
7. **往返校验（核得回，可自动化）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/verify_roundtrip.py" /app/output/result.json \
       --blocks /app/work/blocks.jsonl \
       --raw-text /app/work/raw_pages_text.json \
       --page-count <N> --coverage-min 0.85
   ```
   输出锚点违规 + 每页词覆盖率；覆盖率低的页要么转 OCR、要么在 `uncertainty`
   说明。注意：扫描件文本层为空是**警告不是硬失败**（由 `document.text_layer`
   区分）。
8. **结构校验（交付前必须跑，退出码 0）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/result_schema.py" /app/output/result.json
   ```
9. **交付**：写 `/app/output/result.json`，可编辑产物放 `/app/output`。

## result.json 契约（红方 schema，蓝方超集）

在蓝方 schema 基础上，额外输出可核验的版式与校验信息：

```json
{
  "case_id": "与输入一致",
  "status": "success | partial | failed",
  "document": {"file": "...", "pages": 12, "text_layer": true, "ocr_used": false},
  "metadata": {"title": "...", "authors": ["..."], "affiliations": ["..."],
               "abstract": {"text": "...", "source": {"page": 1, "region": [..]}},
               "keywords": ["..."]},
  "sections": [{"id": "sec-1", "level": 1, "heading": "...",
                "source": {"page": 1, "region": [..]}}],
  "paragraphs": [{"id": "p-1", "text": "逐字", "section": "sec-1",
                  "source": {"page": 1, "region": [..], "zone": "body",
                             "column": 1}}],
  "tables": [{"id": "t-1", "caption": {"text": "Table 1 ..."},
              "matrix": [["Name", "Value"], ["alpha", "0.5"]],
              "merged_cells": [{"row": 0, "col": 0, "colspan": 2, "text": "..."}],
              "source": {"page": 1, "region": [..]}}],
  "figures": [{"id": "f-1", "caption": {"text": "..."}, "page": 1,
               "region": [..], "kind": "figure"}],
  "formulas": [{"id": "eq-1", "text": "E = m c^2", "latex": "E = m c^{2}",
                "number": "(1)", "source": {"page": 1, "region": [..]}}],
  "references": [{"id": "r-1", "text": "...", "source": {"page": 12, "region": [..]}}],
  "footnotes": [{"id": "fn-1", "marker": "*", "text": "...",
                 "source": {"page": 1, "region": [..]}}],
  "headers_footers": [{"page": 1, "kind": "header", "text": "..."}],
  "layout": {"columns": [[72, 324], [324, 540]], "note": "来自 reading_order.py，假设"},
  "verification": {"coverage": [{"page": 1, "ratio": 0.98, "ok": true}],
                   "anchor_violations": [], "pages_without_anchor": []},
  "sources": [{"what": "...", "page": 1, "region": [..], "evidence": "..."}],
  "uncertainty": [{"item": "...", "reason": "...", "status": "..."}],
  "change_records": [{"step": "...", "action": "...", "basis": "..."}]
}
```

`status` 诚实；`failed/partial` 必须带非空 `uncertainty`。

## 脚本（均 Python 3 标准库；`--self-test` 退出码 0）

| 脚本 | 作用 | 正常退出码 |
|---|---|---|
| `layout_normalize.py` | 规范化 block JSONL（坐标排序、控字符、越界告警） | 0 / 输入错误 2 |
| `reading_order.py` | 多栏阅读顺序 + 页眉页脚剔除 | 0 / 输入错误 2 |
| `table_detect.py` | 表格区块：行列、合并单元格、题注 | 0 / 输入错误 2 |
| `verify_roundtrip.py` | 锚点回查 + 词覆盖率回查 | 0=完成（发现记入报告）/ 输入错误 2 |
| `result_schema.py` | result.json 严格 schema + 锚点校验 | 0=通过 / 1=违规 / 2=输入错误 |

CLI 与脚本 `--help` 一致（示例，完整参数见各脚本 `--help`）：

- `python3 layout_normalize.py [-h] [--page-width W] [--page-height H] [--self-test] [blocks_jsonl] [out_jsonl]`
- `python3 reading_order.py [-h] [--top-band F] [--bottom-band F] [--gap-eps P] [--min-column-blocks N] [--min-col-width-frac F] [--min-span-overlap P] [--line-tol P] [--page-height H] [--self-test] [blocks_jsonl] [out_json]`
- `python3 table_detect.py [-h] [--row-tol P] [--col-tol P] [--row-gap P] [--min-cells N] [--min-rows N] [--wide-single-frac F] [--caption-prox P] [--gap-eps P] [--min-col-width-frac F] [--min-span-overlap P] [--whole-page] [--page-height H] [--top-band F] [--bottom-band F] [--self-test] [blocks_jsonl] [out_json]`
- `python3 verify_roundtrip.py [-h] [--blocks FILE] [--raw-text FILE] [--page-count N] [--coverage-min F] [--self-test] [result_json]`
- `python3 result_schema.py [-h] [--self-test] [result_json]`

## 方法边界与创新点（诚实声明）

- **兜底必成（铁律）**：任何脚本报错/崩溃/JSON 解析失败/运行时异常，都必须**落盘一个合法的 `/app/output/result.json`**（至少含 `case_id`、`status`、`status_reason`，并回填 `output_contract` 全部字段），**退出码恒 0**，绝不空手交付。脚本失败不是评测失败：把失败如实写进 `status=partial` + `status_reason`，避免被判 `evaluation_error`。
- **多栏顺序**：用"宽块左边缘聚类"定栏 + "y 带内跨栏优先、同带左→右"排序。创新点是
  把跨栏块、页眉页脚、栏内表格从正文流中分离，且**不依赖第三方 PDF 库**。局限：
  同一页面内若某栏比另一栏显著稀疏，或表格单元格很宽（≥栏宽的 35%），可能误判栏数；
  因此输出恒标 `layout` 为"假设"，并强制渲染核对。
- **表格**：先按栏切分避免把双栏正文误判成双列表格；再用"整页 + 题注锚定"兜底
  找回跨栏宽表。合并单元格由几何跨度推断（colspan），`confidence` 给出可复核的
  置信度。局限：无实线边框、只靠文字对齐推断，必须视觉复核。
- **往返校验**：`verify_roundtrip.py` 把"每页原文词 token"与"解析块 token"做多集合
  比对，给出逐页覆盖率，直接回答"有没有漏行/丢段"，比"看起来像全文"可核验得多。
- **公式**：不做数学理解，只做结构提取（`text` 字面 + `latex` 还原 + 编号 + 页码）。

## 异常处理

- 加密 PDF → `status=failed`，uncertainty 写 `"encrypted"`。
- 无文字层 → OCR；`document.ocr_used=true`，每条 OCR 文本标低置信；覆盖率告警不
  当硬失败。
- 图片型表格/公式 → 渲染图视觉读取，标 `partial`，写明"图像识别，非文本层"。
- 坐标原点不确定 → 先归一化，再渲染一页核对 y 方向，写进 change_records。
- 脚本失败 → 保留 `/app/work` 中间产物，降级 `status`，说明可人工接管位置。

## 最小调用示例（示例，非正式案例结果）

> 以下为示意，用于说明接口与流程，不冒充正式案例结果。

```text
输入 /input/case.json:
  {"case_id": "demo-2", "task": "解析 paper.pdf 的双栏正文与表格",
   "output_contract": ["paragraphs", "tables", "sources"]}

执行:
  python3 "/skills/weekly-skill/scripts/reading_order.py" --self-test
  python3 "/skills/weekly-skill/scripts/table_detect.py" --self-test
  python3 "/skills/weekly-skill/scripts/result_schema.py" --self-test
  # 用 pdf-text-tool 抽文本+坐标 -> raw_dump.jsonl
  python3 "/skills/weekly-skill/scripts/layout_normalize.py" raw_dump.jsonl /app/work/blocks.jsonl
  python3 "/skills/weekly-skill/scripts/reading_order.py" /app/work/blocks.jsonl /app/work/order.json --page-height 792
  python3 "/skills/weekly-skill/scripts/table_detect.py" /app/work/blocks.jsonl /app/work/tables.json --page-height 792
  # 结构化并锚定 -> /app/output/result.json
  python3 "/skills/weekly-skill/scripts/verify_roundtrip.py" /app/output/result.json --blocks /app/work/blocks.jsonl --raw-text /app/work/raw_pages_text.json --page-count 12
  python3 "/skills/weekly-skill/scripts/result_schema.py" /app/output/result.json

示意输出（节选）:
  reading_order.json: {"pages": [{"page": 1, "columns": [[72, 324], [324, 540]],
    "body_ordered": [{"seq": 0, "text": "跨栏标题", "span": true}, ...]}]}
  tables.json: {"tables": [{"id": "table-p1-band0", "page": 1, "columns": 2,
    "rows": [{"cells": ["Name", "Value"]}], "caption": {"text": "Table 1 ..."}}]}
  result.json: {"case_id": "demo-2", "status": "partial", ...}
```
