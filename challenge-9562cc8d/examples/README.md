# 最小调用示例（示意输出，非正式案例结果）

本目录数据为**自造合成样例**，仅用于演示接口，不冒充平台正式案例。

## 1. 检查数据

```bash
python3 scripts/sci_data.py inspect examples/iris.example.csv
```

## 2. 出图

```bash
python3 scripts/sci_data.py plot examples/iris.example.csv examples/plan.example.json /tmp/viz_out
```

输出 `/tmp/viz_out/` 下：`figure.svg`、`figure.png`(300dpi)、`figure.pdf`(字体内嵌)、`caption.txt`。

示例图注（脚本按真实数据生成）：

> scatter sepal_width_cm vs sepal_length_cm by species; n=28

## 3. 组装 result.json

```bash
python3 scripts/make_result.py /input/case.json mapping.json result.json
```

`mapping.json` 需按 `output_contract` 的字段名逐项填值；正式运行时由模型读 `/input/case.json` 后构造。
