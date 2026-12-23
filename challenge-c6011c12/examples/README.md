# 最小调用示例（示意输出，非正式案例结果）

`style_config.example.json` 演示可复用样式配置与素材映射结构（正式运行时由模型从案例参考图抽取）。

`terms.example.csv` 演示术语/标签对照（部分案例提供，`source,target` 两列）。术语统一两条路：
- 素材替换与对象对应（`asset_mapping`）：由生图模型按参考图完成（见 SKILL.md Step 3/4）；
- 纯文字术语统一（`terms`）：写进 `style_config.json` 的 `terms` 字段，由 `unify_svg.py` 确定性替换 `<text>/<tspan>` 文本内容（见脚本第 6 步），保留 SVG 结构与属性。

校验 config（`check.example.json` 结构示意，路径运行时填真实文件）：
```json
{"figures": [
  {"id": "fig1", "path": "fig1.svg", "original": "fig1_orig.svg"},
  {"id": "fig2", "path": "fig2.svg"}
 ],
 "expected_palette": ["#1f77b4"], "expected_fonts": ["Arial"]}
```

```bash
python3 scripts/check_style.py check.example.json /tmp/style_out
# 输出 /tmp/style_out/style_report.json
```

`style_report.json` 给出全系列共有配色/字体、期望配色是否缺失、以及节点数相对原图被改动的图清单。
