# 阅读15｜文献知识图谱构建（Skill: `lit-knowledge-graph-verified`）

Build and independently verify an evidence-anchored knowledge graph from two independent JATS papers (科研阅读 / 文献知识图谱构建). Adds a deterministic tool chain on top of the discipline workflow: entity normalization and alias/namesake merge decision (alias_merge.py), relation direction and evidence-level validation (relation_schema.py), source_id/paragraph_id + verbatim-quote back-check (anchor_backcheck.py), graph export to json/csv/md (graph_export.py), a query runner for >=3 executed queries with evidence (query_runner.py), and a one-command verification closure (verify_loop.py). Use when the task requires a queryable, evidence-bound literature graph whose nodes/edges all trace back to original text and whose merge/conflict decisions are recorded.

## 用途
本目录是「阅读15｜文献知识图谱构建」题目的红蓝对抗胜出版 Skill，采用“模型主答 + 确定性脚本校验”路线。Agent 读取输入材料完成主任务，脚本只校验机械可查的硬错误（对应关系、保真、schema、去重、覆盖），不自动生成或改写内容。

## 脚本清单
| 脚本 | 作用 |
|---|---|
| `scripts/alias_merge.py` | 别名归一化合并（同实体不同写法） |
| `scripts/relation_schema.py` | 关系 schema 校验 |
| `scripts/graph_schema.py` | 图谱 schema 校验 |
| `scripts/anchor_backcheck.py` | 锚点回查（图谱边→原文依据） |
| `scripts/query_runner.py` | 图谱查询执行（一致性自测） |
| `scripts/graph_export.py` | 图谱导出（JSON/RDF） |
| `scripts/verify_loop.py` | 校验闭环 |

## 运行方式（评测环境契约）
- 输入：`/input/case.json` + `/input/task.md` + 材料文件
- 工作目录：`/app/work`
- 输出：`/app/output/result.json`（保留 `case_id` 与全部 `output_contract` 字段，含 `status`/`sources`/`uncertainty`/`change_records`）
- 技能安装路径：`/skills/weekly-skill`

## 自检
每个脚本带 `--self-test`，退出码 0 为通过（全程 `python3 -B` 运行，不产生 `__pycache__`）：
```bash
python3 -B scripts/<脚本名>.py --self-test
```

## 预算与限制
单案例 64 次模型请求 / 900 秒 / 单次响应 16384 token；技能资源 ≤50 个 UTF-8 文本文件、单文件 500KB、总量 2MB、无符号链接。

## 已知边界（诚实声明）
alias_merge 归一化可能误合并不同实体；anchor_backcheck 依赖 Agent 提取的锚点，忠实度靠人工复核。
语义质量（翻译是否达意、润色是否到位、方法是否完整、关系方向、因果 vs 相关）由模型负责；脚本只拦机械硬错，不做语义判定。



## 验证与可复现性（增益可验证性说明）

- **确定性自检**：每个脚本带 `--self-test`，用固定输入验证脚本自身逻辑，退出码 0（全程 `python3 -B` 运行，不产生 `__pycache__`）。
- **本地合成案例**：红蓝对抗阶段用 2–3 个本地合成案例交叉挑刺，覆盖正常样例、故意制造缺陷的对抗样例与边界样例，验证脚本能拦截机械硬错、并对语义等价情形如实放行/降级。
- **诚实声明**：本 Skill 当前的增益证据仅为上述自检与本地案例；**尚未做「加载 Skill vs 基础 Agent」的同模型 A/B 对照**，内部红蓝盲评分不是平台评分，增益是否成立待真实平台分校准后确认。
