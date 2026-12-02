# 阅读01｜文献文档解析（Skill: `reading-parser-verify`）

Parse a scientific PDF into a verifiable structured result with a deterministic tool-verification loop: normalize per-page text/bbox blocks, reconstruct multi-column reading order, detect table regions (rows/columns/merged cells), round-trip-check extraction coverage vs original page text, and validate the final result.json schema + anchors. Stdlib-only scripts, each with --self-test. Use when the task is 文献文档解析 / PDF reading requiring evidence back to page and block region.

## 用途
本目录是「阅读01｜文献文档解析」题目的红蓝对抗胜出版 Skill，采用“模型主答 + 确定性脚本校验”路线。Agent 读取输入材料完成主任务，脚本只校验机械可查的硬错误（对应关系、保真、schema、去重、覆盖），不自动生成或改写内容。

## 脚本清单
| 脚本 | 作用 |
|---|---|
| `scripts/layout_normalize.py` | 版式归一化（输出统一 block JSONL） |
| `scripts/reading_order.py` | 阅读顺序（多栏/多区块排序） |
| `scripts/table_detect.py` | 表格检测（含合并单元格推断） |
| `scripts/result_schema.py` | 组装 result.json |
| `scripts/verify_roundtrip.py` | 往返核验（核得回 / round-trip） |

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
双栏边界可能误判（如 [72,200]/[200,inf]）；合并单元格靠对齐推断；roundtrip 词覆盖存在假阴性。
语义质量（翻译是否达意、润色是否到位、方法是否完整、关系方向、因果 vs 相关）由模型负责；脚本只拦机械硬错，不做语义判定。



## 验证与可复现性（增益可验证性说明）

- **确定性自检**：每个脚本带 `--self-test`，用固定输入验证脚本自身逻辑，退出码 0（全程 `python3 -B` 运行，不产生 `__pycache__`）。
- **本地合成案例**：红蓝对抗阶段用 2–3 个本地合成案例交叉挑刺，覆盖正常样例、故意制造缺陷的对抗样例与边界样例，验证脚本能拦截机械硬错、并对语义等价情形如实放行/降级。
- **诚实声明**：本 Skill 当前的增益证据仅为上述自检与本地案例；**尚未做「加载 Skill vs 基础 Agent」的同模型 A/B 对照**，内部红蓝盲评分不是平台评分，增益是否成立待真实平台分校准后确认。
