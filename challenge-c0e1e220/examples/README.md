# 最小调用示例（示意输出，非正式案例结果）

`twogroup.example.csv` 为自造两独立组样例（对照组 n=25、处理组 n=25，含 1 个缺失）。

```bash
# 1 描述统计 + 组间比较
python3 scripts/sci_data.py stats examples/twogroup.example.csv examples/plan.example.json /tmp/stats_out
# 输出 /tmp/stats_out/stats.json
```

`stats.json` 含描述统计（n/均值/标准差/分位数/Shapiro 正态性）与两两比较结果：脚本自动做正态性+Levene，选 t 检验/Welch/Mann-Whitney U，并给 p、自由度、Cohen's d 及其置信区间、均值差置信区间。
