# 阅读10｜文献总结与结构化笔记（Skill: `lit-structured-notes-verify`）

把一篇真实科研论文转化为与原文章节对齐、字段齐备、锚点可回链、可复用的结构化笔记，并用 5 个纯 stdlib 确定性脚本形成"章节切分种子 → 知识点归并去重 → 章节对齐率/字段完整率/ 锚点覆盖率三率校验"闭环。适用任务：文献总结、结构化笔记、章节摘要、论文卡片、知识点提取、 来源保留。先读 /input/case.json、/input/task.md 与原文，按论文自身章节切分并字段化记录 （研究问题/数据/方法/发现/结论/局限），每条笔记锚点回原文，结论前提条件显式保留，无法判断 写入 uncertainty，交付前所有校验退出码 0。

## 用途
本目录是「阅读10｜文献总结与结构化笔记」题目的红蓝对抗胜出版 Skill，采用“模型主答 + 确定性脚本校验”路线。Agent 读取输入材料完成主任务，脚本只校验机械可查的硬错误（对应关系、保真、schema、去重、覆盖），不自动生成或改写内容。

## 脚本清单
| 脚本 | 作用 |
|---|---|
| `scripts/section_split.py` | 章节切分 |
| `scripts/note_anchors.py` | 笔记锚点（笔记→原文定位） |
| `scripts/note_validator.py` | 笔记完整性校验 |
| `scripts/dedup_merge.py` | 重复笔记去重合并（Dice 相似度） |
| `scripts/structure_check.py` | 结构落地检查（要求项是否覆盖） |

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
dedup_merge 的 Dice 聚类可能误合并语义不同条目；structure_check 弱子串可能误标“落地”。
语义质量（翻译是否达意、润色是否到位、方法是否完整、关系方向、因果 vs 相关）由模型负责；脚本只拦机械硬错，不做语义判定。



## 验证与可复现性（增益可验证性说明）

- **确定性自检**：每个脚本带 `--self-test`，用固定输入验证脚本自身逻辑，退出码 0（全程 `python3 -B` 运行，不产生 `__pycache__`）。
- **本地合成案例**：红蓝对抗阶段用 2–3 个本地合成案例交叉挑刺，覆盖正常样例、故意制造缺陷的对抗样例与边界样例，验证脚本能拦截机械硬错、并对语义等价情形如实放行/降级。
- **诚实声明**：本 Skill 当前的增益证据仅为上述自检与本地案例；**尚未做「加载 Skill vs 基础 Agent」的同模型 A/B 对照**，内部红蓝盲评分不是平台评分，增益是否成立待真实平台分校准后确认。
