---
name: literature-translation-verify
description: >-
  Translate a real scientific paper (PDF or text) into a verifiable bilingual,
  paragraph-aligned result with a deterministic tool-verification loop:
  segment and number source paragraphs, extract candidate terms into a locked
  glossary, translate paragraph-by-paragraph with context, then sweep term
  consistency, check 1:1 paragraph alignment, verify numbers/units/formulas/
  citation markers are preserved, and validate the result.json schema. All
  scripts are Python 3 stdlib with --self-test. Use when the task is 文献翻译 /
  scientific reading requiring a bilingual translation deliverable anchored to
  the source.
---

# 文献翻译 Skill（红方·深度工具校验路线）

在蓝方"先建术语表 → 逐段携带上下文翻译 → 段号对齐 → 逐段回链 → 保护标记 → 不确定标注"
的纪律之上，红方把**可自动化的步骤固化为确定性脚本**，并加"术语一致率 + 段落对齐率 +
保护标记保留率"的校验闭环，让"术语稳 / 段落全 / 关系准 / 可核验"有可复算的数字，而
不是只靠 Agent 自觉。

## 适用条件 / 触发

- 输入：`/input/case.json` 与 `/input/task.md`；实际材料（PDF 或文本）在 `/input` 下或
  由 `case.json` 指明路径。
- 适用：科研论文的标题/摘要/正文/图注/表头/公式/参考文献双语翻译，要求术语统一、
  段号对齐、数字/公式/引用可核验、译文回到原文。
- 脚本是**分段/术语/校验的确定性助手**，不是"即插即用的万能翻译器"。最终译文仍由
  Agent 产生，脚本负责发现漏译、重译、错位、术语漂移与保护标记丢失。

## 运行时契约

- 中间工作文件放 `/app/work`，最终结果 `/app/output/result.json`。
- `result.json` 保留精确 `case_id`，含 `output_contract` 全部字段 + `status`、
  `sources`、`uncertainty`、`change_records`。
- 平台工具（`pdf-text-tool` / `pdf-render-tool` / `ocr-tool` / `latex-compiler` 等）
  **不要硬编码 CLI**，先看其 `--help` 再调用。
- 预算 64 次请求 / 900 秒 / 16384 tokens；中间产物尽早落盘。

## 规范化中间格式：source.json

所有脚本共享一个"原文段落"中间格式：

```json
{
  "file": "paper.pdf",
  "pages": 12,
  "language": "en",
  "paragraphs": [
    {"id": "p-1", "text": "The diffusion coefficient is ...",
     "kind": "body", "page": 1, "region": [72, 100, 540, 114]}
  ]
}
```

- `id`：`p-1..p-N`，连续且与最终译文的段号一一对应。
- `page`：1-based 物理页码；`region`：`[x0,y0,x1,y1]`，PDF points（左上角原点，y 向下）。
  文本输入可先置 `null`，拿到 PDF/页码后再回填。

## 执行流程（工具校验闭环）

1. **读边界**：读 `/input/case.json` + `/input/task.md`，确认 `case_id`、
   `output_contract`、材料路径、证据范围。
2. **抽文本层**：`pdf-text-tool` 逐页抽取文本。无文本层 → `pdf-render-tool` 渲染 +
   `ocr-tool`；`document.ocr_used=true` 并全程标低置信。
3. **分段编号（可自动化）**：
   - 文本输入：`python3 "/skills/weekly-skill/scripts/segment_align.py" --split <原文.txt>
     /app/work/source.json`
   - PDF 输入：Agent 把工具输出映射为 source.json（按页/栏/章节语义边界切段，填
     `page`/`region`）。分段后用 `segment_align.py`（check 模式）核对段号连续。
4. **术语表构建（可自动化 + 人工锁定）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/glossary_build.py" /app/work/source.json \
       /app/work/glossary_candidates.json
   ```
   输出候选术语（acronym / abbr_pair / caps_phrase / compound + 频率 + 上下文）。Agent
   **逐条审定**：翻译、定域、写依据，锁进 `glossary`。**译名一经锁定全篇唯一**。
5. **逐段携带上下文翻译**：一次一段，携带上一段末句 + 下一段首句 + 已锁定术语表。
   保证段号一致、跨页/跨栏/跨章节续接不漏不重；每段写 `source_location`、`basis`、
   `terms_used`；数字/单位/公式/图表编号/文献编号逐字保留。
6. **术语全篇回扫（可自动化）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/term_sweep.py" /app/output/result.json \
       --source /app/work/source.json --report /app/work/term_report.json
   ```
   输出 `term_consistency_rate`、每术语 occurrences/executed/missed、冲突（一词两译）、
   过合并（两词一译）、claimed-but-missing、以及 `--source` 时的高频未收录术语候选。
   退出码 1 表示有漏改：确属漏改则回改术语表/译文后重跑；若为脚本误报（合法改写/术语变体等语义等价情形），保留正确内容并如实降级 `status` + 记录原因，不硬改以过门禁。
7. **段落对齐 + 保护标记回填校验（可自动化）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/segment_align.py" /app/output/result.json
   python3 "/skills/weekly-skill/scripts/protect_verify.py" /app/output/result.json \
       --report /app/work/protect_report.json
   ```
   前者核对段号连续、无漏段/重段；后者核对数字、单位、公式、图表编号、文献编号在译文
   中是否保留（缺失且未标 `uncertain` 的计入 dropped）。退出码 1 = 需复核：确属漏保真则修到 0；脚本误报则保留正确内容、如实降级 `status` 记录原因，不硬改。
8. **结构校验（交付前必须跑，退出码 0）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/result_schema.py" /app/output/result.json
   ```
9. **交付**：写 `/app/output/result.json`，把 `verification` 三率（术语一致率/段落
   对齐率/保护标记保留率）与 notes 写回；可编辑双语对照产物放 `/app/output`。

## result.json 契约（红方 schema，蓝方超集）

在蓝方 schema 基础上，额外输出可核验的校验信息：

```json
{
  "case_id": "与输入一致",
  "status": "success | partial | failed",
  "document": {"file": "...", "pages": 12, "text_layer": true, "ocr_used": false},
  "translation": {
    "source_language": "en",
    "target_language": "zh-CN",
    "title": {"source": "...", "target": "...", "note": "可选"},
    "abstract": {"source": "...", "target": "...", "note": "可选"},
    "paragraphs": [
      {"id": "p-1", "kind": "body", "section": "sec-1",
       "source": "原文逐字", "target": "译文", "terms_used": ["term-1"],
       "source_location": {"page": 1, "region": [..], "column": 1},
       "basis": "译法依据", "uncertain": false, "uncertainty_note": "可选"}
    ],
    "formulas": [{"id": "eq-1", "source": "E = mc^2", "latex": "E=mc^{2}",
                   "number": "(1)", "note": "不译，保留",
                   "source_location": {"page": 1}}],
    "citations": [{"id": "cit-1", "marker": "[12]", "kept": true,
                    "note": "文献编号逐字保留"}]
  },
  "glossary": [
    {"id": "term-1", "source": "diffusion coefficient", "target": "扩散系数",
     "domain": "物理", "occurrences": ["title", "p-1"],
     "basis": "《英汉物理学词汇》规范译名"}
  ],
  "verification": {
    "term_consistency_rate": 1.0,
    "paragraph_alignment_rate": 1.0,
    "protected_token_rate": 1.0,
    "notes": ["来自 term_sweep / segment_align / protect_verify 的报告"]
  },
  "sources": [{"what": "...", "page": 1, "paragraph_id": "p-1", "evidence": "..."}],
  "uncertainty": [{"item": "...", "reason": "...", "status": "..."}],
  "change_records": [{"step": "...", "action": "...", "basis": "..."}]
}
```

`status` 诚实；`partial/failed` 必须带非空 `uncertainty`。

## 脚本（均 Python 3 标准库；`--self-test` 退出码 0）

| 脚本 | 作用 | 正常退出码 |
|---|---|---|
| `segment_align.py` | `--split` 分段编号 source.json / check 段号连续对齐 | split 0/2；check 0=通过/1=违规/2=输入错误 |
| `glossary_build.py` | 候选术语抽取（缩写/定义对/大写短语/复合词） | 0=成功 / 2=输入错误 |
| `term_sweep.py` | 术语表全篇回扫 + 冲突/过合并 + 术语一致率（可 --source 查覆盖率） | 0=通过 / 1=违规 / 2=输入错误 |
| `protect_verify.py` | 数字/单位/公式/图表编号/文献编号抽取与译文回填校验 | 0=通过 / 1=漏检 / 2=输入错误 |
| `result_schema.py` | result.json 严格 schema + 锚点 + 术语唯一性 + 诚实状态 | 0=通过 / 1=违规 / 2=输入错误 |

CLI 与脚本 `--help` 一致（完整参数见各脚本 `--help`）：

- `python3 segment_align.py [-h] [--split] [--self-test] [input] [output]`
- `python3 glossary_build.py [-h] [--min-len N] [--min-freq N] [--self-test] [source_json] [out_json]`
- `python3 term_sweep.py [-h] [--source FILE] [--min-freq N] [--min-rate F] [--report FILE] [--self-test] [result_json]`
- `python3 protect_verify.py [-h] [--min-rate F] [--report FILE] [--self-test] [result_json]`
- `python3 result_schema.py [-h] [--self-test] [result_json]`

## 方法边界与创新点（诚实声明）

- **兜底必成（铁律）**：任何脚本报错/崩溃/JSON 解析失败/运行时异常，都必须**落盘一个合法的 `/app/output/result.json`**（至少含 `case_id`、`status`、`status_reason`，并回填 `output_contract` 全部字段），**退出码恒 0**，绝不空手交付。脚本失败不是评测失败：把失败如实写进 `status=partial` + `status_reason`，避免被判 `evaluation_error`。
- **分段编号**：`--split` 用"空行 + 标题/图题/公式行强制切段"的确定性规则生成连续
  `p-1..p-N`，解决长文跨页/跨栏续译时漏段、重段、错位。局限：标题行与正文同行的
  排版需 Agent 手工再分；`page`/`region` 需 PDF 抽取后回填。
- **术语表构建与回扫**：`glossary_build` 抽取缩写、括号定义对、大写短语、高频复合词
  作为候选（非最终译名）；`term_sweep` 用大小写不敏感、连字符/空格容忍的正则做全篇
  回扫，把每个术语出现位置分为 executed / kept_verbatim / flagged / missed，直接算出
  术语一致率，并检测"一词两译"与"两词一译"。局限：基于字符串匹配，OCR 噪声或形态
  变化（单复数、派生词）可能漏匹配，需视觉复核；per-paragraph 计数是保守近似。
- **保护标记回填**：`protect_verify` 用正则抽取数字、数量（数字+单位）、数值引用、
  作者-年份、公式跨度、式号与图表编号，归一化（全角→半角、去空白）后回查译文，逐条
  列出 dropped。局限：单字符单位/短数字靠紧凑子串判断，可能对"未改数字"过于宽松；
  故它定位"缺失"为主，精确等值仍需人工核对。
- **校验闭环**：三率（术语一致率 + 段落对齐率 + 保护标记保留率）写入 `verification`，
  任何一率 < 1.0 即退出码非 0，形成"翻译 → 校验 → 回改 → 再校验"的闭环。

## 异常处理

- 加密 PDF → `status=failed`，`uncertainty` 写 `"encrypted"`。
- 无文字层 → OCR；`document.ocr_used=true`，每条 OCR 文本标低置信；OCR 噪声段
  `target` 留空并标 `uncertain`，写清"请人工核对原页图像"。
- 图片型公式/表格 → 渲染图视觉读取，标 `partial`，写明"图像识别，非文本层"。
- 语言混杂/原文残缺 → 保留原文片段，标 `uncertain`，说明缺什么。
- 参考文献无法解析 → 保留编号/作者/年份原文，标 `uncertain`，不编造条目。
- 脚本失败 → 保留 `/app/work` 中间产物，降级 `status`，说明可人工接管位置。

## 最小调用示例（示例，非正式案例结果）

> 以下为示意，用于说明接口与流程，不冒充正式案例结果。

```text
输入 /input/case.json:
  {"case_id": "demo-2", "task": "把 paper.txt 翻译为双语对照",
   "output_contract": ["translation", "glossary", "verification", "sources"]}

执行:
  python3 "/skills/weekly-skill/scripts/segment_align.py" --self-test
  python3 "/skills/weekly-skill/scripts/segment_align.py" --split /input/paper.txt /app/work/source.json
  python3 "/skills/weekly-skill/scripts/glossary_build.py" /app/work/source.json /app/work/glossary_candidates.json
  # Agent 审定候选 -> 锁定 glossary -> 逐段携带上下文翻译 -> 写 result.json
  python3 "/skills/weekly-skill/scripts/term_sweep.py" /app/output/result.json --source /app/work/source.json
  python3 "/skills/weekly-skill/scripts/segment_align.py" /app/output/result.json
  python3 "/skills/weekly-skill/scripts/protect_verify.py" /app/output/result.json
  python3 "/skills/weekly-skill/scripts/result_schema.py" /app/output/result.json

示意输出（节选）:
  source.json: {"paragraphs": [{"id": "p-1", "text": "...", "kind": "title"}, ...]}
  term_report.json: {"term_consistency_rate": 1.0, "missed": 0, "conflicts": []}
  align_report.json: {"paragraph_alignment_rate": 1.0, "missing": []}
  protect_report.json: {"protected_token_rate": 1.0, "dropped": 0}
  result.json: {"case_id": "demo-2", "status": "success",
                 "verification": {"term_consistency_rate": 1.0,
                                   "paragraph_alignment_rate": 1.0,
                                   "protected_token_rate": 1.0}, ...}
```
