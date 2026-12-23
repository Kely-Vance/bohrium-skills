# 最小调用示例（示意输出，非正式案例结果）

```bash
# 1 提取论文主线与证据
python3 scripts/pdf_extract.py <paper.pdf> /tmp/extract
# 输出 /tmp/extract/paper.txt + captions.json + sections.json

# 2 按大纲 + 证据映射构建
python3 scripts/deck_tool.py build examples/deck.example.json /tmp/ppt_out
# 输出 /tmp/ppt_out/output.pptx + output.pdf + evidence_map.json（逐页 slide→evidence）

# 3 渲染校验
python3 scripts/deck_tool.py check /tmp/ppt_out/output.pptx /tmp/ppt_chk
```

`examples/deck.example.json` 的每个 slide 带 `evidence` 字段（source/location/kind），演示"每页内容可回溯到论文位置"。
