# 最小调用示例（示意输出，非正式案例结果）

`dirty.example.csv` 为自造样例，人为注入故障：数值哨兵 -999、真缺失、异常高值 99.5、"未检测"文本、两行重复、单位 mg/L 待换算。

```bash
# 1 检查
python3 scripts/sci_data.py inspect examples/dirty.example.csv

# 2 清洗（规则见 rules.example.json）
python3 scripts/sci_data.py clean examples/dirty.example.csv examples/rules.example.json /tmp/clean_out
# 输出 /tmp/clean_out/cleaned.csv + clean_report.json
```

`clean_report.json` 会如实列出每步动作与影响行数（哨兵→缺失、标记异常、去重、单位换算），且数字由清洗后表格重算得到，与结果表一致。
