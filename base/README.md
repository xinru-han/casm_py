# CASM-Python — 中国农业产业模型 Python 版

GAMS 版 CASM(CASM20260514,v2.2.8)的 Python 转写。逐年递归求解
2026–2035 年基准方案(BASE),结果与 GAMS/PATH 输出的
`3RESULTCOM.XLSX` **完全一致**(8798 个单元格全部核对,最大偏差
1.7e-07,即两个求解器的收敛容差量级)。

## 运行

```bash
cd /root/data/CASM/casm_py/base
python3 run_base.py        # 求解 BASE 并输出结果(约 13 秒)
python3 compare.py         # 与 GAMS 的 3RESULTCOM.XLSX 逐单元格比对
```

依赖:`numpy pandas openpyxl`(Python ≥3.10)。
GAMS 数据文件目录默认为 `/root/data/CASM/CASM20260514`,可用环境变量
`CASM_DIR` 覆盖。模型直接读取原 Excel 输入文件(`0DATA.XLSX`、
`2SIMULATION.XLSM`、`1PARAMETER.XLSX`),**不需要安装 GAMS**。

输出:

- `output/3RESULTCOM_PY.XLSX` — 结果工作簿(原模板的副本,数值由
  Python 模型写入,版式与公式不变)
- `output/results_long.csv` — 长表格式结果(sheet, row, year, value),
  便于网站/其他模型读取

## 与 GAMS 源码的对应关系

| GAMS 文件 | Python 模块 | 内容 |
|---|---|---|
| `0DATA.GMS` + `0DATA.XLSX` | `casm/data.py` | 平衡表数据导入、贸易净额化、平衡检查(QBA10) |
| `1CALIBRATION.GMS` | `casm/calib.py` | 投入产出系数、动态集合、各方程常数项校准 |
| `2MODEL.GMS` | `casm/model.py` | 单年 MCP 模型与求解器 |
| `BASE.GMS` + `2SIMULATION.XLSM` | `casm/simulate.py` | 外生增长率、2026–2035 递归动态循环 |
| `4OUTPUT.GMS` + `1PARAMETER.XLSX` | `casm/output.py` | 结果表、碳排放、膳食能量 |
| GDXXRW 调用 | `casm/gdxxrw.py` | 按 INDEX 表读 Excel(复刻 GDXXRW 语义) |

GAMS 源码中的两处按原样保留(为保证结果一致):
`EST0('COTT',T)=SUGA0('ENDSTK',T)` 与
`YC0('SUGB')=QX0('SUGC')/AC0('SUGB')`。

## 求解方法

GAMS 用 PATH 求解 MCP(混合互补问题)。Python 版将模型化简为等价的
核心系统后用 Fischer–Burmeister 半光滑牛顿法求解:

- 给定生产者价格 PX,其余变量(面积、单产、产量、畜产品供给、食用/
  饲用/加工/压榨需求、库存变化等)都由行为方程前向推出;
- 未知量只剩 PX、进口 QM、出口 QE,满足:
  - `TRADEEQ`: QX + QM − QE = QDT(市场出清 ⊥ PX)
  - `EXPTEQ`: PX ≥ 出口平价 ⊥ QE ≥ 0
  - `IMPTEQ`: 进口平价 ≥ PD ⊥ QM ≥ 0
- 化简的等价性由 `Model.__init__` 中的断言逐项验证(变量-方程配对
  与 GAMS MCP 完全相同,包括 `.FX` 固定变量的处理)。

每年求解精度 |F| < 1e-10,远高于 PATH 默认容差。

## 模拟方案(SIM)接口

BASE 之外的方案通过调整外生增长率实现(与 SIM1–SIM8.GMS 的做法一致):

```python
from casm.simulate import run_base

# 例:2026-2035 年稻谷单产年增长率改为 2%(百分数,单位同 2SIMULATION.XLSM)
overrides = {"AYGR0": {("RICE", str(y)): 2.0 for y in range(2026, 2036)}}
d, cal, m, res = run_base(CASM_DIR, growth_overrides=overrides)
```

可覆盖的增长率(维度同 GAMS,均为百分数/年):
`AYGR0`(单产)、`AAGR0`(面积)、`ASMGR0`(畜产品供给)、
`ASUGGR0`(糖)、`AFHGR0`(食用需求,含 C×H 维)、`AFEGR0`(饲用)、
`APGR0`(加工)、`IOMEALGR0`(出粕率)、`IOXWGR0`(损耗率)、
`IOSTVGR0`(库存率)、`PWMGR0`/`PWEGR0`(国际价格)、
`POPHGR0`/`INCPCGR0`/`GDPGR0`/`EXCHGR0`(宏观)。

覆盖接口会校验情景名、符号、键维度以及商品/年份是否真实存在于
`2SIMULATION.XLSM`，并拒绝非有限值和 `<= -100%` 的增长率。
`MMGR0` 虽由原 GAMS 载入，但 `BASE.GMS` 从未应用，故不允许作为有效覆盖项。

`run_base` 返回的 `res` 里有全部逐年变量(QX、AC、YC、QM、QE、QDF、
QDL、QDP、QDC、QDT、PX、PD……),`casm.output.Output` 可把任意一次
运行整理成与 3RESULTCOM 相同的结果表——后续做网站时,前端只需要
`Output(...).all_sheets()` 返回的 DataFrame 字典。

## 校验

- `0DATA` 层:QBA10 平衡检查与 GAMS 完全一致(POTA −14.7,其余 ~1e-12);
- 求解层:11 次求解(2025 基期 + 2026–2035)全部收敛,GAMS 侧 `CASM.lst`
  同样为 11 次 `MODEL STATUS 1 Optimal`;
- 结果层:`compare.py` 对 53 张结果表的 8798 个参考单元格逐格比对,全部一致；
  数值差异、缺失单元格、非有限值或参考总数变化都会返回非零退出码。
