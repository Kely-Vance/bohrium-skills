# 使用示例（阅读14｜Nanopublication）

评测时由 Harness 写入 `/input/case.json`、`/input/task.md` 与材料文件；本 Skill 不预置真实评测案例。

Agent 工作流（以本任务为例）：
1. 读 `/input/task.md` 明确任务与 `output_contract`；
2. 读 `/input/case.json` 与材料文件；
3. 产出中间结果到 `/app/work/draft.json`；
4. 依次运行 `scripts/*.py --self-test` 与对应校验命令（具体命令见 SKILL.md 工作流程）；
5. 组装 `/app/output/result.json`，回填 `output_contract` 全部字段。

> 本目录不包含任何预制答案或真实评测输出；examples/ 仅说明调用方式。
