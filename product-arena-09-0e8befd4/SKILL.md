---
name: nanopub-assertion-verify
description: >-
  Decompose scientific paper paragraphs into single verifiable assertions
  (Nanopublication) and run a deterministic tool-verification loop: strict
  schema + cross-reference check, controlled relation-vocabulary check, evidence
  quote/offsets alignment + decomposition-granularity gate, and machine-readable
  JSON-LD/TriG export, all closed in one verify_loop.py command. Stdlib-only
  scripts with --self-test. Use when the task is 科研阅读 / Nanopublication and
  needs assertion granularity, evidence binding, source traceability, and
  downstream-parsable output.
---

# 科研断言拆解 + 确定性校验闭环 Skill（红方·深度工具校验路线）

在蓝方"六步纪律"之上，红方把「拆得细 / 对得上 / 追得回 / 读得懂」中**可自动化的
步骤固化为一组确定性脚本**，并新增**受控词表校验**与**JSON-LD/TriG 机器可读导出**，
最终用一条 `verify_loop.py` 把全部门禁串成闭环。Agent 仍然负责语义拆解与逐条回原文，
但交付前结构、词表、证据对齐、可解析性全部由脚本硬门禁。

## 适用条件 / 触发

- 输入：`/input/case.json` + `/input/task.md`；论文材料在 `/input` 下或由 case 指明。
- 适用：Nanopublication 生成、断言拆解、证据绑定、来源检索、结构化导出等子场景；
  聚焦"单一断言 + 最小证据 + 完整来源 + 可解析导出"，不声称做完整 RDF 知识库。
- 脚本是**假设生成器 + 校验器**，最终正确性仍由 Agent 逐条回原文核对。

## 运行时契约

- 中间产物 `/app/work`；最终结果 `/app/output/result.json`。
- `result.json` 保留精确 `case_id`、`output_contract` 全部字段 + `status`、
  `nanopublications`、`sources`、`uncertainty`、`change_records`。
- 实际文件与原论文是事实依据；不依据错误标签补造数据。
- 预算 64 次请求 / 900 秒 / 16384 tokens；中间产物尽早落盘。

## 纪律流程（六步 + 校验闭环）

步骤 1–6 与蓝方一致，此处只列要点，完整判据见下：

1. **读边界**：确认 `case_id`、`output_contract`、材料路径、证据范围。
2. **建源文本索引**：逐字写 `/app/work/paragraphs.json`（`text` 必须来自材料）。
3. **拆解（粒度判据）**：单条可判断真假；保留条件/限定；拆并列与因果；主体方向
   准确；`predicate` 用受控词表。整段塞进 `statement` 会被 `evidence_align.py`
   以相似度门禁拦下。
4. **证据绑定（最小充分性判据）**：`quote`=逐字最小片段、`offsets`=字符区间、
   `location`=段落/节/页；只能转述则 `paraphrase`+`inferred`+低置信。
5. **来源元数据**：`provenance.source_id` 指向已声明来源；`sources` 含 title/
   authors/year/version/identifiers；缺失记 `uncertainty`。
6. **逐条回原文**：核对 quote 存在、确实支撑、主体方向正确；不过则降级并记
   `change_records`。

### 校验闭环（交付前必须跑，退出码 0）

```bash
python3 "/skills/weekly-skill/scripts/verify_loop.py" /app/output/result.json \
    --paragraphs /app/work/paragraphs.json \
    --out-dir /app/output
```

`verify_loop.py` 依次执行并汇总：`assertion_schema.py`（结构+交叉引用）→
`vocab_check.py`（受控词表）→ `evidence_align.py`（quote/offsets + 拆解粒度 +
证据最小性）→ `export_np.py --format jsonld`（机器可读导出）。任一门禁失败，整体
退出码 1 并打印 `VERDICT: FAIL (…)`；全部通过才 `VERDICT: PASS`。导出的
`result.jsonld` 与 `result.json` 一起放 `/app/output`。

## result.json 契约（红方 = 蓝方超集）

字段与蓝方一致（见下），红方额外校验：`sources[].version` 缺失会告警、`identifiers`
键限定 `doi/url/arxiv/pmid`、`evidence.minimality` 与 quote 实际长度一致性
（声明 `minimal_contiguous` 却引用整段 → 报错）。

```json
{
  "case_id": "与输入一致",
  "status": "success | partial | failed",
  "custom_predicates": [],
  "nanopublications": [
    {
      "id": "np-1",
      "assertion": {
        "statement": "单条可判断真假的断言",
        "subject": {"label": "主体", "uri": null, "type": null},
        "predicate": "受控关系词",
        "object": {"label": "对象", "uri": null, "value": null, "datatype": null},
        "polarity": "positive | negative | unknown",
        "modifiers": {"condition": "条件", "scope": null, "quantifier": null}
      },
      "evidence": {
        "quote": "最小原文片段",
        "offsets": [start, end],
        "location": {"paragraph_id": "p-1", "section": "Results",
                     "page": 3, "kind": "text"},
        "minimality": "minimal_contiguous | exact | contextual | paraphrase"
      },
      "provenance": {
        "source_id": "src-1",
        "evidence_type": "direct | inferred",
        "support_type": "text_quote | table_cell | figure_region | equation | cross_reference"
      },
      "confidence": {"level": "high | medium | low",
                     "basis": "依据，如 direct_quote_exact"}
    }
  ],
  "sources": [
    {"source_id": "src-1", "title": "…", "authors": ["…"], "year": 2021,
     "version": "v1", "venue": "…",
     "identifiers": {"doi": "…", "url": null, "arxiv": null, "pmid": null}}
  ],
  "uncertainty": [{"item": "…", "reason": "…", "status": "…"}],
  "change_records": [{"step": "…", "action": "…", "basis": "…"}]
}
```

`status` 诚实；`partial/failed` 必须带非空 `uncertainty`。若 `output_contract`
要求不同主字段名，保持每条结构不变、改名/加别名后仍写入 `result.json`。

## 受控关系词表（资源文件，供 vocab_check.py 与导出使用）

词表在 `resources/vocabulary.json`（40 个受控关系词，含 `label`/`category`/
`inverse`/`definition`；`namespace` 为 `http://www.nanopub.org/nschema#`）。要点：

- 每条 `predicate` 必须 ∈ 词表 ∪ `result.json.custom_predicates`，否则
  `vocab_check.py` 退出码 1（"uncontrolled predicate"）。
- 新增关系词 → 写进 `custom_predicates` **且**在 `change_records` 说明理由；否则
  `vocab_check.py` 给"未说明理由"告警。
- 词表里的 IRI 是**技能内稳定标识**（`namespace + label`），不声称是外部本体的正式
  术语（见 `vocabulary.json` 的 `note`）。

## 脚本（均 Python 3 标准库；`--self-test` 退出码 0）

| 脚本 | 作用 | 退出码 |
|---|---|---|
| `scripts/assertion_schema.py` | 严格 schema + 交叉引用 + 来源可追溯性（红方超集） | 0/1/2 |
| `scripts/vocab_check.py` | 受控关系词表校验 + 自定义词理由检查 | 0/1/2 |
| `scripts/evidence_align.py` | 证据对齐 + 拆解粒度 + 证据最小性（红方超集） | 0/1/2 |
| `scripts/export_np.py` | 导出 JSON-LD（默认）或 TriG，并做结构自校验 | 0/1/2 |
| `scripts/verify_loop.py` | 一条命令跑完整闭环 | 0/1/2 |

CLI（与各脚本 `--help` 一致）：

```text
python3 assertion_schema.py [-h] [--self-test] [result_json]
python3 vocab_check.py [-h] [--vocab VOCAB] [--self-test] [result_json]
python3 evidence_align.py [-h] [--paragraphs PARAGRAPHS]
        [--granularity-ratio GRANULARITY_RATIO]
        [--max-statement-chars MAX_STATEMENT_CHARS] [--self-test] [result_json]
python3 export_np.py [-h] [--format {jsonld,trig}] [--out OUT]
        [--vocab VOCAB] [--self-test] [result_json]
python3 verify_loop.py [-h] [--paragraphs PARAGRAPHS] [--vocab VOCAB]
        [--out-dir OUT_DIR] [--format {jsonld,trig}] [--self-test] [result_json]
```

单跑某门禁时：

```bash
python3 "/skills/weekly-skill/scripts/assertion_schema.py" /app/output/result.json
python3 "/skills/weekly-skill/scripts/vocab_check.py" /app/output/result.json
python3 "/skills/weekly-skill/scripts/evidence_align.py" /app/output/result.json \
    --paragraphs /app/work/paragraphs.json
python3 "/skills/weekly-skill/scripts/export_np.py" /app/output/result.json \
    --format jsonld --out /app/output/result.jsonld
```

## 机器可读导出（读得懂）

`export_np.py` 把 `result.json` 变成下游可直接解析的结构：

- `--format jsonld`（默认）：一个 `@context`（nanopub/rdf/rdfs/xsd/prov/dcterms）
  + `@graph`，每个断言一个 Nanopublication 节点（assertion/provenance/
  publicationInfo），外加 `sources` 来源节点。自校验为**可解析 JSON + 必需结构**
  （`json.loads` + `@context`/`@graph` 非空）。
- `--format trig`：W3C TriG，每个 nanopublication 一个命名图。自校验为**结构级**
  （图括号平衡、前缀声明、非空），**不**用完整 RDF 解析器（那需要第三方库），此点
  已诚实声明。

断言中的 `rdf:subject/predicate/object` 用 reification 表示（subject/object 用
节点 + `rdfs:label`），predicate 用 `namespace + label` 的稳定 IRI。

## 自检清单（交付前逐项确认）

- [ ] `case_id` 精确；`output_contract` 字段齐全。
- [ ] 每条 assertion 单一可判断真假；无整段 `statement`。
- [ ] 每条 `quote` 是 `paragraphs.json` 逐字子串；`offsets` 一致。
- [ ] `provenance.source_id` 在 `sources` 中声明；来源元数据完整（缺的记
      `uncertainty`）。
- [ ] `predicate` 全在受控词表/`custom_predicates`；自定义词有理由。
- [ ] `verify_loop.py` 退出码 0；`result.jsonld` 已生成且可被 `json.loads` 解析。

## 异常处理

- **兜底必成（铁律）**：任何脚本报错/崩溃/JSON 解析失败/运行时异常，都必须**落盘一个合法的 `/app/output/result.json`**（至少含 `case_id`、`status`、`status_reason`，并回填 `output_contract` 全部字段），**退出码恒 0**，绝不空手交付。脚本失败不是评测失败：把失败如实写进 `status=partial` + `status_reason`，避免被判 `evaluation_error`。
- 无文本层 → `status=failed/partial` + `uncertainty`；OCR 结果全标低置信。
- 原文无法访问 → `status=failed` + 原因 + 人工接管位置。
- 断言无支撑片段 → 改 `paraphrase`+`inferred`+低置信，不硬造 `quote`。
- 证据跨图表 → `location.kind` 与 `support_type` 标注；无文字则 quote `null` +
  `uncertainty`。
- 脚本任一失败 → 保留 `/app/work` 中间产物，降级 `status`，`change_records` 写明
  可接管位置；不要删除中间产物去掩盖失败。

## 方法边界与创新点（诚实声明）

- **受控词表校验**：把"关系类型错误/主体混淆"变成一个确定性门禁；自定义词必须显式
  声明 + 说明理由，防止自由文本关系漂移。蓝方无此独立脚本。
- **证据最小性一致性**：`evidence_align.py` 测量 quote/段落长度比，并检查
  `minimality` 字段与实际引用长度是否自相矛盾（引用整段却标
  `minimal_contiguous` → 报错）。蓝方只给告警。
- **可解析导出**：JSON-LD/TriG 由脚本确定性生成并自校验，下游 `json.loads` 直接
  可用，无需人工清洗；TriG 的完整 RDF 语义校验依赖外部工具（本技能不含第三方库，
  已声明）。
- **闭环**：`verify_loop.py` 一条命令跑完"拆解粒度 + 证据对齐 + 可解析"校验，避免
  Agent 跳过任一门禁。
- 受控词表 IRI 为技能内标识；`statement` 保留自然语言语义，不做形式逻辑推理；不虚构
  benchmark 分数。

## 最小调用示例（示例，非正式案例结果）

> 以下为示意，用于说明接口与流程，不冒充正式案例结果。

```text
输入 /input/case.json:
  {"case_id": "demo-2", "task": "把某段拆成断言、绑定证据并导出",
   "output_contract": ["nanopublications", "sources"]}

执行:
  python3 "/skills/weekly-skill/scripts/verify_loop.py" --self-test
  # 步骤2: 读论文段落 -> /app/work/paragraphs.json
  # 步骤3-5: 拆断言、绑证据、记来源 -> /app/output/result.json
  python3 "/skills/weekly-skill/scripts/verify_loop.py" /app/output/result.json \
      --paragraphs /app/work/paragraphs.json --out-dir /app/output

示意输出（节选）:
  [schema] VALID: result.json satisfies the red nanopublication contract
  [vocab]  INFO: 2 distinct predicate(s) used; vocabulary has 40 term(s)
  [vocab]  PASS: all predicates are controlled (...)
  [align]  PASS: every assertion's evidence quote aligns (...)
  [export] EXPORT OK: jsonld written (5953 bytes) -> /app/output/result.jsonld
  VERDICT: PASS (schema + vocab + evidence + export)
  result.json: {"case_id": "demo-2", "status": "partial", ...}
```
