---
name: lit-knowledge-graph-verified
description: >-
  Build and independently verify an evidence-anchored knowledge graph from two
  independent JATS papers (科研阅读 / 文献知识图谱构建). Adds a deterministic
  tool chain on top of the discipline workflow: entity normalization and
  alias/namesake merge decision (alias_merge.py), relation direction and
  evidence-level validation (relation_schema.py), source_id/paragraph_id +
  verbatim-quote back-check (anchor_backcheck.py), graph export to json/csv/md
  (graph_export.py), a query runner for >=3 executed queries with evidence
  (query_runner.py), and a one-command verification closure (verify_loop.py).
  Use when the task requires a queryable, evidence-bound literature graph whose
  nodes/edges all trace back to original text and whose merge/conflict decisions
  are recorded.
---

# 文献知识图谱构建 Skill（红方·深度工具校验路线）

在蓝方纪律流程之上，把本题四问中**可机械判定的部分**全部落成确定性标准库脚本，形成
「实体真实出现 + 关系有据 + 锚点可回查 + 查询可执行」的校验闭环。语义判断仍由 Agent
逐条把关，但结构/词汇/关系分级/锚点回查/导出/查询全部可复跑、可审计。

## 适用条件 / 触发

- 输入：`/input/case.json` + `/input/task.md`；材料在 `/input` 下或由 case 指明路径。
- 本题输入形态：两篇独立论文的 JATS 文本，不是 PDF。文件集合：
  - `corpus-manifest.json`：逐篇 DOI / 作者 / 来源哈希 / 许可证；
  - `material.json`：两篇正文段落汇总索引；
  - `primary-material.json`：原论文；`secondary-material.json`：新增论文。
- 位置是 JATS `paragraph_id`，**不是 PDF 页码**；行内公式/上下标已线性化。
- 根 DOI/title/authors 属于**第一篇**；两篇各自独立 `source_id` 与元数据。

## 运行时契约

- 中间产物放 `/app/work`；最终结果 `/app/output/result.json`。
- 预算：64 次模型请求 / 900 秒 / 16384 tokens；每步尽早落盘中间产物，再增量完善。
- `result.json` 必须：保留精确 `case_id`；含 `output_contract` 全部字段；含诚实 `status`、
  `graph`、`queries`、`merges`、`conflicts`、`sources`、`uncertainty`、`change_records`。
- 每个实质节点/边用独立 `source_id` + `paragraph_id` + 原文短引；未报告/源内冲突明确保留。
- 同篇多种文件格式共享同一 `source_id`，**不算跨篇证据**；不把不同论文的条件/样本/数值
  合成一个结论。

## 纪律流程（七步 + 一条命令闭环）

### 步骤 1：读边界与来源清单

读 `/input/case.json`/`/input/task.md`；解析 `corpus-manifest.json` 为每篇建立独立
`source_id`（建议 `P1`=primary、`P2`=secondary），逐篇记录自己的 DOI/作者/许可证/哈希。
根 DOI/title/authors 只属第一篇，不套到第二篇。

### 步骤 2：建段落索引

把两篇段落逐字存成 `/app/work/paragraphs.json`：

```json
{"P1": {"p-1": "……"}, "P2": {"p-5": "……"}}
```

（也接受 `{"paragraphs": [{"source_id", "paragraph_id", "text"}]}` 形式；两篇都在同一索引，
用 source_id 区分。）

### 步骤 3：抽实体 + 归一/合并判定（抽得准、对得齐）

只为原文真实出现的对象建节点，类型限
`researcher | material | method | task | metric | finding | other`；每个节点
`anchors[]` 非空且逐字。**禁止常识补全、禁止推断未提供数值。**

别名/缩写/同名用 `alias_merge.py` 做**确定性提案**（不自动合并）：

```bash
python3 "/skills/weekly-skill/scripts/alias_merge.py" --graph /app/output/result.json \
    --abbrev-map /app/work/abbrev_map.json
```

- 输出 `merge_proposals`（exact_normalized_match / 缩写展开）与 `conflict_flags`
  （namesake_risk）。Agent 依据这些提案，**有证据才合并**：合并写进 `merges[]`，同名不同
  对象写进 `conflicts[]`（`keep_separate`）。不强迫每个别名合并。

### 步骤 4：连关系 + 关系分级（连得对）

受控关系词表（与脚本一致；新词写 `custom_relations` 并记 `change_records`）：

`uses, applies, employs, evaluates, performs, measures, reports, compares,
outperforms, underperforms, equals, supports, contradicts, causes, produces,
yields, is_a, part_of, associated_with, co_occurs_with`

证据强度 `evidence_level ∈ direct | reported | inferred | co_occurrence`；共现/转述/推测
**不是 direct**；比较/因果/支持/矛盾/分类关系不得用 `inferred|co_occurrence`；比较/因果/
支持/矛盾必须带 `condition`。方向 `source → target` 与原文一致。

### 步骤 5：来源绑定 + 回查

每条锚点 `{source_id, paragraph_id, quote}`；`quote` 必须是原文逐字短引。用
`anchor_backcheck.py` 回查：source 存在、paragraph_id 存在于该 source、quote 逐字为段落
子串（空白归一化，容忍线性化公式，不接受转述）。

### 步骤 6：执行 ≥3 个查询（查得到、回得去）

用 `query_runner.py` 对图谱实际执行查询，每条结果带证据：

```bash
python3 "/skills/weekly-skill/scripts/query_runner.py" --graph /app/output/result.json \
    --query-file /app/work/queries.json --out /app/output/query_results.json
```

查询类型：`nodes_by_type`、`node_lookup`、`neighbors`、`edges_by_relation`、`path`、
`weak_edges`、`cross_paper`。把执行结果（results/evidence/uncertain）合并进
`result.json` 的 `queries[]`。

### 步骤 7：导出 + 一条命令闭环

```bash
python3 "/skills/weekly-skill/scripts/graph_export.py" --graph /app/output/result.json \
    --out-dir /app/output/graph_export
python3 "/skills/weekly-skill/scripts/verify_loop.py" --graph /app/output/result.json \
    --paragraphs /app/work/paragraphs.json --queries /app/work/queries.json \
    --abbrev-map /app/work/abbrev_map.json --out-dir /app/output/graph_export
```

`verify_loop.py` 依次跑 schema → 关系 → 锚点回查 → 归一/合并 → 导出 → 查询，全部退出码 0
才 `VERDICT PASS`。这是"实体真实出现 + 关系有据 + 锚点可回查"的确定性闭环。

## result.json 契约（红方，与蓝方同构 + 完整工具链）

```json
{
  "case_id": "与输入一致",
  "status": "success | partial | failed",
  "graph": {
    "nodes": [
      {"id": "n1", "label": "规范名", "entity_type": "method", "note": null,
       "anchors": [{"source_id": "P1", "paragraph_id": "p-1",
                    "quote": "原文短引", "surface": "原文写法"}]}
    ],
    "edges": [
      {"id": "e1", "source": "n1", "target": "n2", "relation": "outperforms",
       "polarity": "positive", "evidence_level": "direct", "condition": "适用条件",
       "evidence": [{"source_id": "P1", "paragraph_id": "p-2", "quote": "原文短引"}]}
    ]
  },
  "queries": [
    {"query_id": "q1", "text": "……", "type": "nodes_by_type",
     "args": {"entity_type": "method"}, "results": [{"node_ids": ["n1"]}],
     "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "原文短引"}],
     "uncertain": []}
  ],
  "merges": [
    {"canonical_id": "n1", "merged_surfaces": ["BERT", "…(BERT)"],
     "basis": "parenthetical_abbreviation", "decision": "merge",
     "evidence": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "BERT"}]}
  ],
  "conflicts": [
    {"node_a": "n3", "node_b": "n4", "kind": "namesake_conflict",
     "reason": "同名不同对象", "decision": "keep_separate",
     "evidence": [{"source_id": "P1", "paragraph_id": "p-2", "quote": "……"}]}
  ],
  "sources": [
    {"source_id": "P1", "title": "…", "authors": ["…"], "doi": "…", "license": "…",
     "source_hash": "…", "file": "primary-material.json", "paper_role": "primary"},
    {"source_id": "P2", "title": "…", "authors": ["…"], "doi": "…", "license": "…",
     "source_hash": "…", "file": "secondary-material.json", "paper_role": "secondary"}
  ],
  "uncertainty": [{"item": "…", "reason": "…", "status": "…"}],
  "change_records": [{"step": "…", "action": "…", "basis": "…"}],
  "custom_relations": []
}
```

## 脚本（均 Python 3 标准库；`--self-test` 退出码 0）

| 脚本 | 作用 | 退出码 |
|---|---|---|
| `scripts/graph_schema.py` | 结构/枚举/id 唯一/交叉引用/来源声明 | 0 通过 / 1 违规 / 2 输入错误 |
| `scripts/relation_schema.py` | 关系类型/方向/证据分级/condition/polarity 约束 | 0 通过 / 1 违规 / 2 输入错误 |
| `scripts/anchor_backcheck.py` | source_id/paragraph_id/quote 逐字回查（含查询/合并/冲突证据） | 0 通过 / 1 未解析 / 2 输入错误 |
| `scripts/alias_merge.py` | 实体归一 + 别名/同名合并与冲突提案（不自动合并） | 0 成功 / 2 输入错误 |
| `scripts/graph_export.py` | 导出 graph.json/nodes.csv/edges.csv/graph.md + 回读校验 | 0 成功 / 1 回读不一致 / 2 输入错误 |
| `scripts/query_runner.py` | 执行 ≥3 个查询并返回证据 | 0 成功 / 2 输入错误 |
| `scripts/verify_loop.py` | 一条命令跑完整校验闭环 | 0 全过 / 1 有失败 / 2 用法错误 |

CLI（与各脚本 `--help` 一致）：

```text
python3 graph_schema.py [-h] [--self-test] [--quiet] [result_json]
python3 relation_schema.py [-h] [--self-test] [result_json]
python3 anchor_backcheck.py [-h] [--paragraphs PARAGRAPHS] [--self-test] [result_json]
python3 alias_merge.py [-h] [--graph GRAPH] [--abbrev-map ABBREV_MAP] [--out OUT] [--self-test]
python3 graph_export.py [-h] [--graph GRAPH] [--out-dir OUT_DIR] [--self-test]
python3 query_runner.py [-h] [--graph GRAPH] [--query QUERY] [--query-file QUERY_FILE] [--out OUT] [--self-test]
python3 verify_loop.py [-h] [--graph GRAPH] [--paragraphs PARAGRAPHS] [--queries QUERIES]
        [--abbrev-map ABBREV_MAP] [--out-dir OUT_DIR] [--self-test]
```

query_runner 内联查询语法：`--query "nodes_by_type:entity_type=method"`，可重复；
`--query-file` 是 `[{"query_id","type","args"}]` 数组。

## 自检清单（交付前逐项确认）

- [ ] `case_id` 精确；根 DOI/标题/作者只属第一篇；两篇各自 sources 元数据齐全。
- [ ] 每个节点 anchors 非空且逐字；无常识补全节点；未提供数值未推断。
- [ ] 每条边 evidence 非空；证据分级与原文一致；比较/因果/支持/矛盾带 condition。
- [ ] 跨篇合并有依据（merges）；同名不同对象 keep_separate（conflicts）；同篇多格式未当跨篇。
- [ ] ≥3 个查询已用 query_runner 实际执行，结果/证据/不确定合并进 result.json。
- [ ] `verify_loop.py` 六阶段全部退出码 0，`VERDICT PASS`。

## 异常处理

- **兜底必成（铁律）**：任何脚本报错/崩溃/JSON 解析失败/运行时异常，都必须**落盘一个合法的 `/app/output/result.json`**（至少含 `case_id`、`status`、`status_reason`，并回填 `output_contract` 全部字段），**退出码恒 0**，绝不空手交付。脚本失败不是评测失败：把失败如实写进 `status=partial` + `status_reason`，避免被判 `evaluation_error`。
- 材料缺失/不可读 → `status=failed/partial` + `uncertainty`，写明可人工接管位置。
- 实体无原文 → 不建节点；关系仅共现/转述 → 不建 direct 边，降级或写 `uncertainty`。
- 别名/缩写无法确定 → `alias_merge.py` 只给提案，不合并；同名不同对象保留 + conflicts。
- 未报告数值/源内冲突 → 写 `uncertainty`/`conflicts`，不推断不合成。
- 查询无结果 → 合法空结果（results=[]）并说明；未知查询类型/参数错误 → 退出码 2 并给原因。
- 任一门禁失败 → 修 graph 后重跑，不降级冒充 success。

## 方法边界（诚实声明）

- 受控词表是技能内稳定 token，不声称与外部本体对齐；不做形式逻辑推理。
- 脚本是确定性门禁与确定性决策支持：能机械判定结构/枚举/关系分级/锚点逐字回原文/归一
  提案/导出/查询；"quote 语义上是否真支撑该关系"与"缩写展开是否为两篇同一对象"仍需
  Agent 依据证据最终确认。
- `verify_loop.py` 的 alias_merge 阶段只产出提案，不把提案写入 result.json（合并必须
  Agent 确认后显式写入 merges）。
- 不虚构 benchmark 分数；增益以可复核运行结果为准。

## 最小调用示例（示例，非正式案例结果）

> 以下为示意，用于说明接口与流程，不冒充正式案例结果。

```text
输入 /input/case.json:
  {"case_id": "demo-kg-2", "task": "把两篇论文建成带证据的知识图谱",
   "output_contract": ["graph", "queries", "merges", "conflicts", "sources"]}

执行:
  python3 "/skills/weekly-skill/scripts/verify_loop.py" --self-test
  # 步骤1-2: 读 manifest/材料 -> /app/work/paragraphs.json + /app/work/abbrev_map.json
  # 步骤3-6: 抽实体、连关系、alias_merge 提案、query_runner 执行>=3查询 -> result.json
  python3 "/skills/weekly-skill/scripts/verify_loop.py" --graph /app/output/result.json \
      --paragraphs /app/work/paragraphs.json --queries /app/work/queries.json \
      --abbrev-map /app/work/abbrev_map.json --out-dir /app/output/graph_export

示意输出（节选）:
  [graph_schema] exit=0
      PASS: graph schema contract satisfied (5 nodes, 4 edges)
  [relation_schema] exit=0
      PASS: relation direction/type/evidence discipline satisfied
  [anchor_backcheck] exit=0
      PASS: all 20 anchor(s) resolve to source paragraphs verbatim
  [alias_merge] exit=0
      {"merge_proposals": [...], "conflict_flags": [...], "unmatched": []}
  [graph_export] exit=0
      EXPORT OK: graph.json, nodes.csv, edges.csv, graph.md written to ...
  [query_runner] exit=0
      wrote 3 query result(s) to ...
  VERDICT PASS: all 6 stages passed
```
