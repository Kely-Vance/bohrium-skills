# 科研绘图｜系列图素材与风格统一 Skill — 提交说明

## 好任务

一篇论文/一套汇报里的多张插图，同类对象画法不同、配色不统一、字体不一致；新增或替换一张图又得重新调视觉细节，很难让整套图统一。现有 Agent 常把"统一"做成"重画"，科学内容被改、对象数量与版面朝向走样，且没有可复用的样式规则。

本 Skill 面向"系列图素材复用与风格统一"，核心是：抽取一份可复用样式规则与素材映射，逐图统一对象画法/图标/配色/字体，同时保留科学内容、版面朝向与节点数，新增图继续沿用同一份规则。明确不自行创造科学内容、不以"顶刊风格/去 AI 味"为唯一标准。

## 好作品

入口 `SKILL.md` 给出六步工作流与可复用产物模板；`scripts/unify_svg.py` 是确定性 SVG 样式统一脚本（按 style_config 的 palette/font/线宽只改视觉属性、保留元素与内容，作为 image_generate 产不出 SVG 时的可编辑 SVG 兜底），`scripts/check_style.py` 是确定性一致性校验器（从 SVG 提取配色/字体/元素数量，比对期望规则与原图节点数），`scripts/make_result.py` 生成 result.json。

关键设计：
1. **按真实输入落地**——读 `inputs/series/` 下的多张 SVG（series_a/b/c）+ `style.json`（参考样式）+ `assets_map.json`（素材映射）+ 素材 SVG +（可选）`terms.csv`，逐张记录版面朝向与节点数基线；
2. **生图工具用官方约定**——调用 DeepSeek Harness 的 `image_generate`（带 `referenceImages` 1–5 张参考图）逐图统一，而不是让模型凭空重画；若运行时 resources.yaml 工具名不同则以 resources.yaml 为准；
3. **规则先抽取/采用**——style.json 已给则直接采用，否则从参考图抽配色/字体/画法/图标写成 style_config.json，全系列共用；
4. **素材映射显式可复用**——asset→target 单独落盘 asset_map.json，新增/替换图继续沿用；
5. **一致性可测**——check_style.py 报告全系列共有配色/字体与节点数改动，发现即重生成。

## 好效果

本地用自造 SVG 验证：`check_style.py` 能从两张 SVG 提取共有配色与字体、报告期望配色缺失项、以及节点数是否相对原图改动。以上为合成样例验证，未声称在平台正式案例或基准上跑过分；生图工具缺失、SVG 无法解析等情形会如实报告而非虚构。
