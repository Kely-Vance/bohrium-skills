# 最小调用示例（示意输出，非正式案例结果）

`template.example.json` 为自造大纲，演示套模板构建与样式覆盖。

```bash
# 1 读模板结构
python3 scripts/deck_tool.py info <模板.pptx>

# 2 按模板构建（template 字段指向模板；style 可显式覆盖字体/字号/强调色）
python3 scripts/deck_tool.py build examples/template.example.json /tmp/ppt_out
# 输出 /tmp/ppt_out/output.pptx + output.pdf + evidence_map.json + build_report.json

# 3 渲染校验
python3 scripts/deck_tool.py check /tmp/ppt_out/output.pptx /tmp/ppt_chk
```

`build_report.json` 的 render_status 应为 pdf_rendered；`check_report.json` 的 page_count_match 应为 true。
