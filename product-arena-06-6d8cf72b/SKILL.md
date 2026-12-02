---
name: lit-structured-notes-verify
description: >-
  把一篇真实科研论文转化为与原文章节对齐、字段齐备、锚点可回链、可复用的结构化笔记，并用
  5 个纯 stdlib 确定性脚本形成"章节切分种子 → 知识点归并去重 → 章节对齐率/字段完整率/
  锚点覆盖率三率校验"闭环。适用任务：文献总结、结构化笔记、章节摘要、论文卡片、知识点提取、
  来源保留。先读 /input/case.json、/input/task.md 与原文，按论文自身章节切分并字段化记录
  （研究问题/数据/方法/发现/结论/局限），每条笔记锚点回原文，结论前提条件显式保留，无法判断
  写入 uncertainty，交付前所有校验退出码 0。
---
# 文献总结与结构化笔记 Skill（红方·深度工具校验路线）

在蓝方"按原文章节切分 → 字段化记录 → 锚点回链 → 前提条件显式保留 → 无法判断标注"的纪律
之上，红方把**可自动化的步骤固化为确定性脚本**，并加"章节对齐率 + 字段完整率 + 锚点覆盖率"
三率校验闭环，让"对得上 / 留得住 / 找得回"有可复算的数字，而不是只靠 Agent 自觉。

## 适用条件 / 触发

- 输入：`/input/case.json` 与 `/input/task.md`；实际材料（PDF/JATS/文本）在 `/input` 下或
  由 `case.json` 指明路径。
- 适用：单篇科研论文的章节化总结、字段化笔记、知识点清单、可回链证据记录、多篇论文卡片
  并排比较。
- 脚本是**确定性助手 + 门禁**，不是阅读器：正文阅读与字段语义由 Agent 依据原文完成，脚本
  负责产出章节种子、归并重复条目、并在交付前量化验证。

## 运行时契约

- 中间文件放 `/app/work`，最终结果写 `/app/output/result.json`。
- `result.json` 保留精确 `case_id`，含题面 `output_contract` 声明字段 + `status`、
  `sources`、`uncertainty`、`change_records`。
- 平台 PDF 工具先看其 `--help` 再调用，不硬编码 CLI；无文字层则渲染 + OCR 并标低置信。
- 预算 64 次请求 / 900 秒 / 16384 tokens；尽早落盘诚实中间产物，再增量完善。

## 执行流程（工具校验闭环）

1. **读边界**：读 `/input/case.json` + `/input/task.md`，确认 `case_id`、`output_contract`、
   材料路径、证据范围。记 `change_records`。
2. **抽文本层**：逐页抽取文本存 `/app/work/paper.txt`。无文字层 → 渲染 + OCR，
   `paper_meta.ocr_used=true`，OCR 文本标低置信。**以原文为唯一事实依据。**
3. **章节切分种子（可自动化）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/section_split.py" /app/work/paper.txt \
       --out /app/work/sections_seed.json
   ```
   输出候选章节（heading/level/role_guess/行区间）。Agent **逐节核对原文**，修正或确认
   `role_guess`，整理成最终 `structure`（保持论文自身顺序，不用通用模板）。
4. **字段化记录**：逐节写 `notes`。必需覆盖 `research_question / data / method / finding /
   conclusion / limitation`；`condition` 作为独立条目或写进 finding/conclusion 的
   `conditions`。论文未报告某类信息时写 `certainty=absent` 的诚实条目，不删字段。
5. **锚点回链**：每条笔记 ≥1 锚点（`section_id` + page/figure/table/quote 至少一项），
   quote 用 ≤300 字符原文短引文。方法/结果/讨论/结论章节必须有笔记锚定。
6. **知识点归并去重（可自动化）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/dedup_merge.py" /app/output/result.json \
       --out /app/output/result.json
   ```
   同 type 内把完全重复/高度相似（Dice≥0.7）条目合并：锚点/条件/关系取并集，引用自动重映射，
   每步合并写入 `change_records` 与 `merge_report`。**必须人工复核 merge_report**，避免
   措辞相同但含义不同的条目被误合并。
7. **三率校验（交付前必须全过，退出码 0）**：
   ```bash
   python3 "/skills/weekly-skill/scripts/structure_check.py" /app/output/result.json \
       --paper /app/work/paper.txt
   python3 "/skills/weekly-skill/scripts/note_validator.py" /app/output/result.json
   python3 "/skills/weekly-skill/scripts/note_anchors.py" /app/output/result.json
   ```
   - `structure_check` → **章节对齐率**：每个 structure 标题是否在原文中真实存在且顺序一致。
   - `note_validator` → **字段完整率**：必需六类 note 是否齐备、schema 是否合法。
   - `note_anchors` → **锚点覆盖率**：每条笔记锚点是否解析、关键章节是否被覆盖。
   把三率写进 `verification`；任一 error 回改对应条目后重跑，warning 尽量消掉，消不掉的
   写进 `uncertainty`。
8. **交付**：写 `/app/output/result.json`，`status` 诚实；可编辑笔记产物（如 Markdown/卡片）
   放 `/app/output` 并可附 PDF/PNG 预览。

## result.json 契约（红方在蓝方 schema 上增加 verification）

```json
{
  "case_id": "与 /input/case.json 一致",
  "status": "success | partial | failed",
  "paper_meta": {"title": "...", "authors": ["..."], "year": "2020", "venue": "...",
                 "doi": "...", "material_files": ["paper.pdf"], "language": "en",
                 "ocr_used": false},
  "structure": [
    {"section_id": "S1", "heading": "Introduction", "role": "introduction",
     "pages": "1-3", "purpose": "提出问题", "argument_order": "承接背景，提出研究问题"}
  ],
  "notes": [
    {"note_id": "N001", "type": "research_question", "text": "本文研究 X 是否影响 Y。",
     "anchors": [{"section_id": "S1", "page": "2", "paragraph": 3,
                  "figure": null, "table": null, "quote": "we ask whether X ..."}],
     "conditions": [], "certainty": "reported", "status": "confirmed",
     "conflicts_with": [], "related_to": []}
  ],
  "comparison_fields": {"research_question": "...", "data": "...", "method": "...",
                        "population_or_scope": "...", "main_finding": "...",
                        "limitation": "..."},
  "verification": {"structure_alignment_rate": 1.0,
                   "field_completeness_rate": 1.0,
                   "anchor_coverage_rate": 1.0,
                   "notes": ["来自 structure_check / note_validator / note_anchors 报告"]},
  "sources": [{"what": "...", "page": "2", "section_id": "S1", "evidence": "..."}],
  "uncertainty": ["未报告：外部验证"],
  "change_records": [{"step": "structure", "action": "...", "basis": "原文章节标题"}]
}
```

### 字段字典（与蓝方一致）

- `structure[].role`：`title | abstract | introduction | background | method | data |
  results | discussion | conclusion | limitation | reference | appendix | other`。
- `notes[].type`：`research_question | hypothesis | data | method | condition | finding |
  conclusion | limitation | concept | variable | comparison | gap | other`。
- `notes[].certainty`：`reported / inferred / unclear / conflicting / absent`。
- `notes[].status`：`confirmed / needs_verification / unverified`。
- `anchors`：`section_id`（必填）+ `page`（"3" 或 "3-4"）/`paragraph`/`figure`/`table`/
  `quote`（≤300 字符）至少一项。
- 必需 note 类型（缺一即 error）：`research_question, data, method, finding, conclusion,
  limitation`。推荐：`condition, concept, variable, comparison, gap`。

## 脚本（均 Python 3 标准库；`--self-test` 退出码 0）

| 脚本 | 作用 | 退出码 |
|---|---|---|
| `section_split.py` | 文本章节切分种子（标题检测 + role_guess + 行区间） | 0=成功 / 2=输入错误 |
| `dedup_merge.py` | 同 type 知识条目归并去重（Dice≥0.7，锚点/条件/关系并集 + 引用重映射） | 0=成功 / 2=输入错误 |
| `structure_check.py` | 章节对齐：structure 标题是否在原文真实存在且顺序一致 | 0=通过 / 1=违规 / 2=输入错误 |
| `note_validator.py` | result.json 严格 schema + 字段完整率 | 0=通过 / 1=违规 / 2=输入错误 |
| `note_anchors.py` | 锚点解析 + 关键章节覆盖 + 定位符格式（锚点覆盖率） | 0=通过 / 1=违规 / 2=输入错误 |

CLI 与脚本 `--help` 一致（完整参数见各脚本 `--help`）：

- `python3 section_split.py [-h] [--out FILE] [--self-test] [input]`
- `python3 dedup_merge.py [-h] [--out FILE] [--threshold THRESHOLD] [--self-test] [input]`
- `python3 structure_check.py [-h] [--paper FILE] [--json] [--self-test] [result_json]`
- `python3 note_validator.py [-h] [--json] [--self-test] [path]`
- `python3 note_anchors.py [-h] [--json] [--self-test] [path]`

`dedup_merge --threshold` 默认 0.7；`structure_check` 的 `--paper` 在非 `--self-test`
下必填；`note_validator/note_anchors/dedup_merge` 的 `path/input` 缺省时依次尝试
`/app/output/result.json`、`./result.json`。

## 方法边界与创新点（诚实声明）

- **兜底必成（铁律）**：任何脚本报错/崩溃/JSON 解析失败/运行时异常，都必须**落盘一个合法的 `/app/output/result.json`**（至少含 `case_id`、`status`、`status_reason`，并回填 `output_contract` 全部字段），**退出码恒 0**，绝不空手交付。脚本失败不是评测失败：把失败如实写进 `status=partial` + `status_reason`，避免被判 `evaluation_error`。
- **章节切分**：`section_split` 用编号标题 / 关键词标题 / 全大写短行三类确定性规则给出
  `role_guess` 种子，防止 Agent 退回通用摘要模板。局限：行内标题不切分，偶发短句误检为
  标题——输出是候选清单，必须视觉复核。
- **归并去重**：`dedup_merge` 用 NFKC + 小写 + 去标点归一后做字符 2-gram Dice 相似度聚类，
  合并重复/近重复条目并重映射交叉引用。局限：纯字符串相似，不理解语义；措辞相同但含义
  不同的条目可能被误合并，故必须复核 `merge_report`。
- **章节对齐率**：`structure_check` 验证每个 structure 标题都能在原文文本中定位（整行/
  后缀/子串/弱子串四级），且顺序不颠倒，直接量化"对得上"。
- **三率闭环**：`structure_alignment_rate + field_completeness_rate +
  anchor_coverage_rate` 写入 `verification`，任一 < 1.0 或任一脚本退出码非 0 即回改，
  形成"切分 → 记录 → 归并 → 校验 → 回改 → 再校验"闭环。

## 异常处理

- 加密/权限受限 PDF → `status=failed`，`uncertainty` 写 `"encrypted/权限受限"`。
- 扫描件/无文字层 → OCR；`paper_meta.ocr_used=true`，OCR 文本标低置信，写
  `"请人工核对原页图像"`。
- 双栏错序 → 按语义读序重建段落，`change_records` 记录重排依据；拿不准标
  `needs_verification`。
- 图表/公式缺失或图片型 → 标注"图像识别，非文本层"，结论标 `unverified`。
- 超长文 → 按章节分批读、每批落盘，绝不一次读完导致中间结果丢失。
- 非中文论文 → 笔记可用中文，`quote` 与数值保留原文，术语首次出现附原文。
- 脚本失败 → 保留 `/app/work` 中间产物，降级 `status`，写清可人工接管位置。

## 自检清单（交付前逐项确认）

- [ ] 5 个脚本 `--self-test` 均退出码 0。
- [ ] `section_split` 种子已逐节核对，`structure` 与论文自身顺序一致。
- [ ] `dedup_merge` 已运行且 `merge_report` 经人工复核。
- [ ] 必需六类 note 齐备；结论/发现的前提条件写进 `conditions` 或独立 `condition` 条目。
- [ ] 每条笔记 ≥1 锚点，锚点可解析且带定位符；方法/结果章节被覆盖。
- [ ] 三率写入 `verification` 且均为 1.0（或已在 `uncertainty` 说明未达标原因）。
- [ ] `case_id` 一致，`status` 诚实，`partial/failed` 时 `uncertainty` 非空。

## 最小调用示例（示例，非正式案例结果）

> 以下为示意，用于说明接口与流程，不冒充正式案例结果。

```text
输入 /input/case.json:
  {"case_id": "demo-06", "task": "对 paper.txt 做结构化笔记",
   "output_contract": ["paper_meta", "structure", "notes", "comparison_fields",
                        "verification", "sources"]}

执行:
  python3 "/skills/weekly-skill/scripts/section_split.py" --self-test
  python3 "/skills/weekly-skill/scripts/dedup_merge.py" --self-test
  python3 "/skills/weekly-skill/scripts/structure_check.py" --self-test
  python3 "/skills/weekly-skill/scripts/note_validator.py" --self-test
  python3 "/skills/weekly-skill/scripts/note_anchors.py" --self-test
  python3 "/skills/weekly-skill/scripts/section_split.py" /input/paper.txt --out /app/work/sections_seed.json
  # Agent: 核对 sections_seed -> structure -> 写 notes(锚点+conditions) -> result.json
  python3 "/skills/weekly-skill/scripts/dedup_merge.py" /app/output/result.json --out /app/output/result.json
  python3 "/skills/weekly-skill/scripts/structure_check.py" /app/output/result.json --paper /app/work/paper.txt
  python3 "/skills/weekly-skill/scripts/note_validator.py" /app/output/result.json
  python3 "/skills/weekly-skill/scripts/note_anchors.py" /app/output/result.json

示意输出（节选）:
  sections_seed.json: {"sections": [{"section_id": "sec-1", "heading": "Introduction",
                                    "role_guess": "introduction", ...}]}
  structure_check:  OK: structure grounded in paper (rate=1.000, 0 warnings)
  note_validator:   OK: schema valid, no errors (0 warnings)
  note_anchors:     OK: anchors resolve and key sections covered (rate=1.000, 0 warnings)
  result.json:      {"case_id": "demo-06", "status": "success",
                     "verification": {"structure_alignment_rate": 1.0,
                                       "field_completeness_rate": 1.0,
                                       "anchor_coverage_rate": 1.0}, ...}
```
