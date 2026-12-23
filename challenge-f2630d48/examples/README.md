# 最小调用示例（示意输出，非正式案例结果）

`label_mapping.example.json` 演示标签映射结构：required_language 为案例要求语言，labels 每条的 expected 取自对照表、actual 填生成图上的实际文字（模型生成后用视觉核对填入）。

```bash
# 文字/语言版本核对（有原图与生成图时加像素差异提示）
python3 scripts/check_labels.py examples/label_mapping.example.json /tmp/check_out
# 输出 /tmp/check_out/labels_check.json
```

`labels_check.json` 逐标签给 match（exact/contains/mismatch）、language、language_ok，并汇总 n_exact / n_mismatch / n_language_violation。
