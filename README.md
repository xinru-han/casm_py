# CASM Python — 中国农业产业模型 Python 版

GAMS 版 CASM(中国农业产业模型,v2.2.8)的 Python 转写及扩展。

## 目录结构

```
casm_py/
├── base/              CASM 基准模型(BASE 情景 2026–2035)
│   ├── casm/          核心模块(数据、校准、求解器、输出)
│   ├── run_base.py    运行 BASE 情景入口
│   ├── compare.py     与 GAMS 结果比对验证
│   └── README.md      详细文档
├── beef/              牛肉贸易政策模拟(CATM 专项)
│   ├── casm/          继承自 base 的模型副本
│   ├── beef_policy.py 配额/关税政策机制
│   ├── beef_run.py    全情景求解 & 与参考结果比对
│   └── README_CN.md   实现细节与复现报告
└── README.md          本文件
```

## 快速开始

### 基准模型(BASE 情景)

```bash
cd base
python3 run_base.py        # 求解 BASE 情景 2026–2035(约 13 秒)
python3 compare.py         # 与 GAMS 的 3RESULTCOM.XLSX 逐单元格比对
```

输出:
- `output/3RESULTCOM_PY.XLSX` — 结果工作簿
- `output/results_long.csv` — 长表格式结果

### 牛肉政策模拟

```bash
cd beef
python3 beef_run.py        # 求解 170 个政策情景(约 1 分钟)
```

输出:
- `beef_python_results.csv` — 全情景结果(产量、净进口、价格)
- `beef_comparison.csv` — 与 2026-06-23 参考运行的比对(max dev ≤ 0.06%)

## 技术特点

### BASE 情景

- **完整性**: 55 张结果表、8798 个单元格与 GAMS/PATH 完全一致
- **求解器**: Fischer–Burmeister 半光滑牛顿法(代替 PATH),精度 |F| < 1e-10
- **依赖**: 仅需 Python ≥3.10 + numpy/pandas/openpyxl,**无需 GAMS 许可证**
- **输入**: 直接读取 0DATA.XLSX、2SIMULATION.XLSM、1PARAMETER.XLSX(emulated GDXXRW)

### 牛肉模拟

两套政策机制:
- **配额政策(数量驱动)**: 固定净进口,生产者价格出清市场
- **关税/汇率/组合(价格驱动)**: 固定生产者价格,产需与贸易内生调整

两套均对完整一般均衡系统重解(其他市场通过交叉价格、饲料联系联动)。

## 模拟方案接口(SIM)

除 BASE 外,可通过调整外生增长率实现自定义情景:

```python
from casm.simulate import run_base

# 例: 2026–2035 年稻谷单产年增长率改为 2.0%
overrides = {"AYGR0": {("RICE", str(y)): 2.0 for y in range(2026, 2036)}}
d, cal, m, res = run_base(CASM_DIR, growth_overrides=overrides)
```

覆盖的增长率: `AYGR0`(单产)、`AAGR0`(面积)、`ASMGR0`(畜产品)、
`AFHGR0`(食用需求)、`AFEGR0`(饲用)、`APGR0`(加工)、国际价格、宏观参数等。

返回的 `res` 包含全部逐年变量; `casm.output.Output` 可整理为结果表。

## 后续开发

- 网站前端: 用户输入情景文本 → Claude API 解析 → 调用 `run_base()` → 输出结果
- 模型链接: 与其他部门模型(市场、政策等)的接口
- 扩展: 新商品、区域、政策工具的参数化添加

## 文件清单

### base/ 核心模块

| 文件 | 内容 |
|---|---|
| `casm/gdxxrw.py` | Excel INDEX 表读取(emulated GDXXRW) |
| `casm/data.py` | 平衡表数据导入(对应 0DATA.GMS) |
| `casm/calib.py` | 校准系数与常数项(对应 1CALIBRATION.GMS) |
| `casm/model.py` | 单年 MCP 求解器(对应 2MODEL.GMS) |
| `casm/simulate.py` | 递归动态循环(对应 BASE.GMS) |
| `casm/output.py` | 结果表与宏观指标(对应 4OUTPUT.GMS) |

### beef/ 牛肉模拟

| 文件 | 内容 |
|---|---|
| `beef_policy.py` | 配额/关税政策机制与求解接口 |
| `beef_run.py` | 170 个情景矩阵循环 & CSV 输出 |

## 验证

- **数据层**: QBA10 平衡检查与 GAMS CASM.lst 完全一致
- **求解层**: 11 次求解(2025 base + 2026–2035)全部收敛
- **结果层**: 55 张表 8798 单元格逐一核对,最大偏差 1.7e-07(求解器精度限)

## 作者与联系

韩昕儒 (韩 Xinru) — 中国农业科学院农业经济与发展研究所 (IAED/CAAS)  
Email: hanxinru888@gmail.com

## 许可

代码基于 GAMS CASM 源码及用户定制需求。
