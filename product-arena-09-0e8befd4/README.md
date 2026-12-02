# 阅读14｜Nanopublication（Skill: `nanopub-assertion-verify`）

Decompose scientific paper paragraphs into single verifiable assertions (Nanopublication) and run a deterministic tool-verification loop: strict schema + cross-reference check, controlled relation-vocabulary check, evidence quote/offsets alignment + decomposition-granularity gate, and machine-readable JSON-LD/TriG export, all closed in one verify_loop.py command. Stdlib-only scripts with --self-test. Use when the task is 科研阅读 / Nanopublication and needs assertion granularity, evidence binding, source traceability, and downstream-parsable output.

## 用途
本目录是「阅读14｜Nanopublication」题目的红蓝对抗胜出版 Skill，采用“模型主答 + 确定性脚本校验”路线。Agent 读取输入材料完成主任务，脚本只校验机械可查的硬错误（对应关系、保真、schema、去重、覆盖），不自动生成或改写内容。

## 脚本清单
| 脚本 | 作用 |
|---|---|
| `scripts/assertion_schema.py` | 断言 schema（subject/predicate/object） |
| `scripts/evidence_align.py` | 证据对齐（断言→原文定位） |
| `scripts/vocab_check.py` | 受控词表校验（关系/术语） |
| `scripts/export_np.py` | Nanopublication 导出 |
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
vocab_check 受控词表可能过窄；evidence_align 的对齐为启发式，需人工复核断言与证据的语义一致。
语义质量（翻译是否达意、润色是否到位、方法是否完整、关系方向、因果 vs 相关）由模型负责；脚本只拦机械硬错，不做语义判定。



## 验证与可复现性（增益可验证性说明）

- **确定性自检**：每个脚本带 `--self-test`，用固定输入验证脚本自身逻辑，退出码 0（全程 `python3 -B` 运行，不产生 `__pycache__`）。
- **本地合成案例**：红蓝对抗阶段用 2–3 个本地合成案例交叉挑刺，覆盖正常样例、故意制造缺陷的对抗样例与边界样例，验证脚本能拦截机械硬错、并对语义等价情形如实放行/降级。
- **诚实声明**：本 Skill 当前的增益证据仅为上述自检与本地案例；**尚未做「加载 Skill vs 基础 Agent」的同模型 A/B 对照**，内部红蓝盲评分不是平台评分，增益是否成立待真实平台分校准后确认。
