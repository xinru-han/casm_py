# 产业价值链：CASM 全产业链核算

基年 2023，默认复用相邻 `io_impact` 的 221 部门 B 层、SAM 和卫星账户。

- `valuechain.py`：food dollar、17 部门画像、28 食品农户份额和组间比较。
- `run_valuechain.py`：严格主流程，输出 `output/*.csv`。
- `technical_report_zh.md` / `technical_report_en.md`：中英文技术报告。
- `价值链核算报告.md`：审计后结果摘要。

食品排除饲料 `13018`、烟草和“其他种植产品”混合残差；饲料仍属农资并计入
加工去向。路径使用 `CASM_IO_IMPACT_DIR`、`CASM_RUNS_PKL` 和
`CASM_MACRO_DATA_DIR`。pickle 只允许可信本地文件。

```bash
python3 run_valuechain.py
python3 run_valuechain.py --allow-partial  # 仅诊断
```

严格结果：食物篮子 13.459 万亿元，`beta=0.323`、`kappa=1.760`，加回
烟草后的 IO/住户比值 1.1941。输出包括 72 行 food dollar、17 行画像、三张
28 行农户份额、14 行五等份、1 行对账和 5 行组间比较。
