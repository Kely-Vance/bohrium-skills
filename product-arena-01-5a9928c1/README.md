# 阅读03｜文献翻译（Skill: `literature-translation-verify`）

Translate a real scientific paper (PDF or text) into a verifiable bilingual, paragraph-aligned result with a deterministic tool-verification loop: segment and number source paragraphs, extract candidate terms into a locked glossary, translate paragraph-by-paragraph with context, then sweep term consistency, check 1:1 paragraph alignment, verify numbers/units/formulas/ citation markers are preserved, and validate the result.json schema. All scripts are Python 3 stdlib with --self-test. Use when the task is 文献翻译 / scientific reading requiring a bilingual translation deliverable anchored to the source.

## 用途
本目录是「阅读03｜文献翻译」题目的红蓝对抗胜出版 Skill，采用“模型主答 + 确定性脚本校验”路线。Agent 读取输入材料完成主任务，脚本只校验机械可查的硬错误（对应关系、保真、schema、去重、覆盖），不自动生成或改写内容。

## 脚本清单
| 脚本 | 作用 |
|---|---|
| `scripts/glossary_build.py` | 从输入提取/构建术语表（受控词表） |
| `scripts/segment_align.py` | 段落对齐检查（译文段落与原文段落对应） |
| `scripts/term_sweep.py` | 术语一致性校验（术语表 vs 译文） |
| `scripts/protect_verify.py` | 数字/图表公式编号保真校验 |
| `scripts/result_schema.py` | 组装 result.json（补齐 output_contract 字段） |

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
term_sweep 逐段计数偏松、protect_verify 对短数字/单位组合可能漏检；跨语言合法改写（单位换算、术语变体）需人工复核。
语义质量（翻译是否达意、润色是否到位、方法是否完整、关系方向、因果 vs 相关）由模型负责；脚本只拦机械硬错，不做语义判定。



## 验证与可复现性（增益可验证性说明）

- **确定性自检**：每个脚本带 `--self-test`，用固定输入验证脚本自身逻辑，退出码 0（全程 `python3 -B` 运行，不产生 `__pycache__`）。
- **本地合成案例**：红蓝对抗阶段用 2–3 个本地合成案例交叉挑刺，覆盖正常样例、故意制造缺陷的对抗样例与边界样例，验证脚本能拦截机械硬错、并对语义等价情形如实放行/降级。
- **诚实声明**：本 Skill 当前的增益证据仅为上述自检与本地案例；**尚未做「加载 Skill vs 基础 Agent」的同模型 A/B 对照**，内部红蓝盲评分不是平台评分，增益是否成立待真实平台分校准后确认。
