---
name: paper-to-academic-ppt
description: 论文转学术 PPT Skill：从论文提取主线（问题/方法/结果/限制），设计页级主张与图表引用，按模板生成可编辑演示稿与讲解备注，保留每页证据映射并校验导出渲染。文本/图表注/章节提取与 pptx 构建由确定性脚本完成，模型负责主线抽取、页结构组织、证据对齐与讲解逻辑，不做段落搬运、不编造图表。
---

# 论文转学术 PPT Skill

## 运行环境约定

- 本 Skill 挂载于 `/skills/weekly-skill`，所有脚本在 `/skills/weekly-skill/scripts/`（下方命令已用绝对路径）。
- 输入：`/input/case.json` + `/input/task.md` + 材料；工作目录 `/app/work`；最终产物 `/app/output/result.json` 与图/表文件。
- 直接按下方命令执行即可，无需 `cd`。

## 用途与边界

输入：论文 PDF + 模板（.pptx）+ 受众/时长/页数约束。
输出：可编辑 pptx + 渲染 PDF + 页级证据映射 + 讲解备注 + result.json。

**不处理**：论文精读结论生成、科研绘图美化、学术写作润色。只负责「论文内容 → 可讲、可核验、可编辑的学术 PPT」。

## 硬规则

1. **主线不是段落搬运**：按论文自身贡献组织页序（问题→方法→关键证据→结论→限制），不做摘要逐段贴页。
2. **每页可回溯**：每页内容对应论文的图/表/章节/数据，编号、单位、图注保留，不张冠李戴、不改写事实。
3. **讲解备注≠复读页面**：备注写过渡、强调点、可能被追问的补充证据。
4. **图表区分**：示意图不当实验数据、他人结果不当本文结果；引用编号与正文一致。
5. **模板与渲染**：套模板母版/版式；导出 PDF 页数一致、字体不替换、版面不崩。
6. 先读 `/input/case.json`（case_id、output_contract）与 `task.md`，`ls` 定位论文 PDF 与模板。
7. **逐字证据（save by value）**：result.json 每个字段值 = 脚本输出的原始值（页数、文件路径、字号、溢出数等），禁止改写/重算/手写；写"已完成"不等于完成。

## 工作流

### Step 0 读任务与契约
读 case.json + task.md（受众、时长、页数上限、模板要求）。

### Step 1 提取论文主线与证据
```
python3 /skills/weekly-skill/scripts/pdf_extract.py <paper.pdf> <输出目录>
```
产出 `paper.txt`（分页全文）、`captions.json`（图/表编号+图注+页）、`sections.json`（章节标题+页）。据此：
- 主线：研究问题、核心做法、关键证据、结论、限制各 1 句（用自己的话，但数字/结论忠于原文）。
- 证据库：每张图/表/公式的编号、所在页、一句话说明，供页面引用。

### Step 2 页级大纲（每页一个主张）
按主线排页序，每页写：主张、要点（≤6 条短语）、引用哪张图/表/章节、讲解备注。信息密度：一页一个主张，要点是短语不是段落。

### Step 3 按模板生成
写 spec.json（evidence 字段逐页填来源定位）：
```json
{"template": "<模板.pptx>",
 "slides": [
   {"layout": "Title Slide", "title": "...", "notes": "开场：一句话问题",
    "evidence": {"source": "paper.pdf", "location": "Title/Abstract", "kind": "text"}},
   {"layout": "Title and Content", "title": "Key Result", "bullets": ["..."],
    "notes": "强调图3；可能被问：样本量",
    "evidence": {"source": "paper.pdf", "location": "Fig 3", "kind": "figure"}}]}
```
```
python3 /skills/weekly-skill/scripts/deck_tool.py build <spec.json> <输出目录>
```
产出 output.pptx + PDF + `evidence_map.json`（slide→evidence 逐页映射）。

### Step 4 逐页核对（必查）
1. `python3 /skills/weekly-skill/scripts/deck_tool.py check <deck.pptx> <校验目录>` → 看 page_count_match 与 pdf_fonts（字体内嵌/Type3）。
2. `evidence_map.json` 每页都有来源定位，图/表编号与论文 `captions.json` 对得上。
2. 打开 PDF 抽查：数字/单位/方法名/结论与论文一致，无溢出、无字体替换。
3. 备注是否与页面互补（非复读），过渡是否通顺。
4. 有问题改 spec 重跑。

### Step 5 写 result.json 收尾
1. 按 output_contract 逐字段填 mapping.json。P 系列契约（已确认 P2，P1/P3 同族）为字段列表 `["case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"]`，填法：
   ```json
   {"status": "completed",
    "editable_source": "output.pptx",
    "export_artifact": "output.pdf",
    "content_map": [{"slide": 1, "role": "开场", "source": "paper.pdf Sec1"}],
    "compliance_checks": {"page_count_match": true, "pdf_fonts": "embedded"},
    "exceptions": []}
   ```
   `editable_source`=最终可编辑 pptx 文件名、`export_artifact`=渲染 PDF 文件名，两值必须真实存在于 `/app/output`；`content_map`/`compliance_checks`/`exceptions` 取自 evidence_map.json 与 check_report.json，逐字回填。若 case.json 的 output_contract 字段名不同，以 case.json 为准。
2. `python3 /skills/weekly-skill/scripts/make_result.py /input/case.json mapping.json /app/output/result.json`
3. 复制 output.pptx、output.pdf、evidence_map.json、paper.txt、build_report.json 到 /app/output/。
4. status/sources/uncertainty/change_records 如实写；页数超限、图表缺失、公式为图片等如实标注。

## 证据映射规则

- `evidence.location` 用论文真实编号：`Fig 3`、`Table 2`、`Sec 4.2`、`Eq (1)`、`p.12`。
- 引用图必须来自 `captions.json`；找不到的图不引用，不编编号。
- 数值搬运只允许从 `paper.txt` 原文逐字核对后写入，禁止取整改写。

## 异常处理

| 情况 | 处置 |
|---|---|
| 图表无法提取/图为位图 | 引用原图并注明"原图引用"，不重绘 |
| 公式为图片 | 截图引用，不 OCR 臆造 |
| PDF 加密/无法解析 | 记录失败，status=partial，说明缺什么 |
| 模板占位符不足 | 用最接近版式并记录替代 |
| 字体缺失/页数超限 | 如实标注，不硬塞 |

## 收尾自检与预算兜底

每完成一步就把产物落到 `/app/output`，尽早跑 make_result.py 写一版 result.json（字段不全也可，预算兜底）；全部完成后跑 selfcheck.py，按 FAIL/WARN 清单补漏改错。

## 脚本速查

```
python3 /skills/weekly-skill/scripts/pdf_extract.py <paper.pdf> <输出目录>
python3 /skills/weekly-skill/scripts/deck_tool.py build <spec.json> <输出目录>
python3 /skills/weekly-skill/scripts/deck_tool.py check <deck.pptx> <校验目录>
python3 /skills/weekly-skill/scripts/make_result.py <case.json> <mapping.json> <result.json>
python3 /skills/weekly-skill/scripts/selfcheck.py <result.json> --case /input/case.json --base <输出目录>
```
依赖 python-pptx（缺失时 pip install python-pptx）、pdftotext(poppler)、LibreOffice(soffice)。
