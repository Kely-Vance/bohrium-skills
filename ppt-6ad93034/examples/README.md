# 最小调用示例（示意输出，非正式案例结果）

```bash
# 1 从大纲生成整稿
python3 scripts/deck_tool.py build examples/deck.example.json /tmp/ppt_v1
# 输出 /tmp/ppt_v1/output.pptx + output.pdf + evidence_map.json

# 2 局部编辑（改标题/正文、加页、删页）
python3 scripts/deck_tool.py edit examples/edit.example.json /tmp/ppt_v1/output.pptx /tmp/ppt_v2
# 输出 /tmp/ppt_v2/output.pptx + output.pdf + edit_report.json（逐条 changes）

# 3 渲染校验
python3 scripts/deck_tool.py check /tmp/ppt_v2/output.pptx /tmp/ppt_chk
```

`edit_report.json` 会列出 set_title / set_bullets / add_slide / remove_slide 等每步动作；每轮用独立目录即可回溯。
