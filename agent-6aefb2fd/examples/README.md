# 最小调用示例（示意输出，非正式案例结果）

`multistep.example.csv` 为自造三组样例（含 1 个缺失）。

```bash
# 一键五段编排：inspect → clean → stats → plot → report
python3 scripts/sci_data.py pipeline examples/multistep.example.csv examples/config.example.json /tmp/pipe_out
```

输出 `/tmp/pipe_out/` 下：`clean/cleaned.csv`、`stats/stats.json`、`plot/figure.*`、`pipeline_report.json`（含每步结果与执行顺序）。报告数字、表格、图形全部来自同一份中间结果。
