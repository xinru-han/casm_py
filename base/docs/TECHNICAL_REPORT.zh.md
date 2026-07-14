# CASM Python 基准模型技术报告（base）

**版本**：2026-07 · **代码**：`/root/data/CASM/casm_py/base/` · **仓库**：`git@github.com:xinru-han/casm_py.git`

---

## 1. 背景与目标

CASM（China Agricultural Sector Model，中国农业产业模型）是一个**递归动态、局部均衡、可贸易**的中国农业部门模型。原版用 GAMS 编写（`CASM20260514`，v2.2.8），以 PATH 求解混合互补问题（MCP）：基年 2025，逐年递归投影 2026–2035。工作簿含 47 个商品标签，其中 29 个进入市场出清，含 15 个有面积方程的作物。

本模块 `base/` 是该 GAMS 版本的 **Python 方程一致转写**，也是整个 `casm_py` 仓库的**权威基准**——其余所有模块（`base_land/` 国家总播种面积约束、`grid/` 网格化土地竞争、`casm_prov/` 省级模型、`casm-world` 联合模型等）都在 `base/` 之上扩展。因此本报告是 CASM Python 家族的**规范参考**。

目标只有一条，且已达成：

> **在不安装 GAMS 的前提下，用纯 Python 精确复现 GAMS/PATH 的输出 `3RESULTCOM.XLSX`。**

复现精度：**8798 个单元格全部核对，最大偏差 1.7e-07**——即两个求解器收敛容差的量级，而非模型层面的差异。Python 版直接读取原始 Excel 输入（`0DATA.XLSX`、`2SIMULATION.XLSM`、`1PARAMETER.XLSX`），经一个复刻 GDXXRW 语义的读取器载入，**完全不需要 GAMS 运行环境**。整轮求解（基年 + 10 个投影年）约 **13 秒**。

**范围界定**：`base/` 只做**忠实转写**，不引入任何 GAMS 中没有的新机制。所有"更真实"的扩展（土地总量刚性、空间竞争、省级分解）都留给下游模块，以保证 `base/` 与 GAMS 源码的可逐格对照关系不被污染。

---

## 2. 与 GAMS 源码的对应关系

Python 端严格按 GAMS 的 `.GMS` 文件分工，做到一个 GAMS 阶段对应一个 Python 模块，便于逐段对照与回归：

| GAMS 文件 | Python 模块 | 内容 |
|---|---|---|
| `0DATA.GMS` + `0DATA.XLSX` | `casm/data.py` | 平衡表数据导入、贸易净额化、平衡检查（QBA10）|
| `1CALIBRATION.GMS` | `casm/calib.py` | 投入产出系数、动态集合、各方程常数项校准 |
| `2MODEL.GMS` | `casm/model.py` | 单年 MCP 模型与求解器 |
| `BASE.GMS` + `2SIMULATION.XLSM` | `casm/simulate.py` | 外生增长率、2026–2035 递归动态循环 |
| `4OUTPUT.GMS` + `1PARAMETER.XLSX` | `casm/output.py` | 结果表、碳排放、膳食能量 |
| GDXXRW 调用 | `casm/gdxxrw.py` | 按 INDEX 表读 Excel（复刻 GDXXRW 语义）|

**GDXXRW 语义复刻**：GAMS 原本用 `GDXXRW` 工具把 Excel 表转成 GDX 参数，靠工作簿里的 `INDEX` 表声明每个符号从哪张 sheet、哪个区块、以什么维度读入。`casm/gdxxrw.py` 直接读这张 `INDEX` 表并按同样语义把 Excel 区块解析成带维度键的字典，因此 Python 端拿到的每个参数与 GAMS `$LOAD` 得到的数值逐格一致。

**两处 GAMS 源码"怪癖"按原样保留**（否则无法逐格对齐，属于对 GAMS 行为的忠实复刻，而非笔误）：

```
EST0('COTT',T) = SUGA0('ENDSTK',T)
YC0('SUGB')    = QX0('SUGC') / AC0('SUGB')
```

前者把糖（`SUGA`）的期末库存观测写到棉花（`COTT`），后者用甘蔗（`SUGC`）产量除以甜菜（`SUGB`）面积计算甜菜单产。两者在 GAMS 里就是这么写的，Python 忠实照搬以确保数值一致。

---

## 3. 模型结构与方程

### 3.1 总体逻辑：给定价格，其余变量前向可推

CASM 的核心洞见（也是 Python 化简的基础）是：**只要给定生产者价格 `PX`，模型的其余变量都能由行为方程递归地前向算出**——面积 `AC`、单产 `YC`、产量 `QX`、畜产品供给、食用/饲用/加工/压榨需求、损耗、库存变化等，无一例外。`casm/model.py` 的 `Model.forward(px, yp)` 就是这条前向映射的实现，返回一整套逐格的模型变量。

以主要行为方程为例（均为对数线性、常弹性形式）：

| 变量 | 方程（示意） | 说明 |
|---|---|---|
| 单产 `YC` | `YC = AY · PX^EYP` | 自价格单产响应，弹性 `EYP` |
| 面积 `AC` | `AC = AA · exp(EAP · log PX)` | 交叉价格面积响应，弹性矩阵 `EAP` |
| 作物产量 `QX` | `QX = YC · AC` | 单产 × 面积 |
| 畜产品 `QX` | 由供给指数 `ASM·exp(ESP·logPX)` 与饲料成本 `FECOST` 联立闭式解出 | 内含饲料成本内生 |
| 食用需求 `QDF` | `AFH · exp(EDFPH·logPD) · INCPC^EDFIH`，逐户型 H 再乘人口 | 价格弹性 `EDFPH` + 收入弹性 `EDFIH` |
| 饲用需求 `QDL` | `Σ AFE · IOXL · QX(畜)` | 饲料投入系数 × 畜产品产量 |
| 加工需求 `QDP` | `AP · PD^ELAP · GDP^ELAGDP · POP^ELAPOP`（糖料另走 `ASUG·(PX_SUGA/PX)^SUGOUTELA`）| 加工品需求 |
| 压榨需求 `QDC` | 由出粕率 `IOMEAL` 反推油籽压榨量 | 粕产量 → 油籽 |

畜产品供给这一步值得单说：它把**饲料成本 `FECOST` 以闭式代入**，避免了 GAMS 里 `FECOST` 作为额外变量。当饲料成本 `kcost>0` 且投入弹性 `η>0` 时，产量为

```
QX_lvs = ( Plvs · kcost^η )^(1/(1-η))
```

其中 `Plvs = ASM·exp(ESP·logPX)`；`kcost=0 且 η=0` 的退化情形直接取 `QX_lvs = Plvs`。这一步在 `forward` 内解析完成，无需额外迭代。

### 3.2 市场出清与贸易：真正的未知量

前向映射把变量维度压到只剩三组未知量——**生产者价格 `PX`、进口 `QM`、出口 `QE`**。它们由如下互补条件（MCP）确定，与 GAMS 的方程-变量配对完全一致：

$$
\text{TRADEEQ}(c):\quad QX_c + QM_c - QE_c - QDT_c = 0 \quad\perp\quad PX_c\ \text{自由}
$$

$$
\text{EXPTEQ}(c):\quad PX_c - PWE_c\cdot EXCH\cdot(1-MARGWE_c) \ge 0 \quad\perp\quad QE_c \ge 0
$$

$$
\text{IMPTEQ}(c):\quad PWM_c\cdot EXCH\cdot(1+MARGWM_c) - PD_c \ge 0 \quad\perp\quad QM_c \ge 0
$$

其中 `QDT` 是总需求（食用+饲用+种用+加工+压榨+其他+损耗+库存变化），`PD = PX·(1+MARGD)` 是国内销售价，`PWE/PWM` 是世界离岸/到岸价，`EXCH` 是汇率，`MARGWE/MARGWM/MARGD` 是各类贸易与流通加价。

- **TRADEEQ** 是国内市场出清（供给+进口−出口=总需求），对应自由变量 `PX`；
- **EXPTEQ** 是出口平价条件：只有国内价升到出口平价之上，出口 `QE` 才为正；
- **IMPTEQ** 是进口平价条件：只有进口到岸价压到国内价之下，进口 `QM` 才为正。

### 3.3 油粕的特殊处理与固定库存

油（`COIL`）和粕（`CMEAL`）的产量不走面积-单产，而由需求缺口反推，并**固定基年贸易量**（`QMM/QMO/QEM/QEO` 取自基年 `QM0/QE0`）：粕产量 = 饲用需求 − 基年进口 + 基年出口；油产量 = 食用需求 − 基年进口 + 基年出口。压榨需求 `QDC` 再由粕产量经出粕率 `IOMEAL` 反算油籽。糖料链（`SUGA/SUGB/SUGC`）与 `MPSUGCRPA` 映射把糖料加工需求 `QDP` 经 `IOSUG` 转成糖产量。这些都是对 `2MODEL.GMS` §2.1.2 的直接复刻。

### 3.4 结构自洽断言

`Model.__init__` 中用一批断言把"化简的等价性"**逐项钉死**，确保 Python 的变量-方程配对与 GAMS MCP 完全一致：

- `PXFREE == IQDT`：有自由价格的品种恰好是有 TRADEEQ 出清方程的品种；
- 每个 `IQDT` 行都有对应的 `PD`（供 IMPTEQ 用）；
- 每个正的基年加工需求都被某个方程覆盖（`IQDPM` 或糖料）；
- 饲用需求只出现在 `CFEED` 品种、压榨需求只出现在油籽；
- 凡价格为零（`~PXFREE`）的品种，任何弹性都不得指向它。

这些断言在构造 `Model` 时执行，等于把"GAMS↔Python 结构对齐"做成了显式运行时检查。

---

## 4. 求解方法

GAMS 用 **PATH** 求解上述 MCP。Python 版不复刻 PATH，而是利用第 3.1 节的前向可推性，把整个年度系统化简为**只含 `PX, QM, QE` 的等价核心系统**，再用 **Fischer–Burmeister 半光滑牛顿法**求解（`casm/model.py` 的 `residual` / `solve_year` / `_jacobian`）。

**残差构造**：未知量在对数价格空间 `z=[log PX, QM, QE]` 中求解（保证价格恒正）。市场出清残差直接是 `(QX+QM−QE−QDT)/scale_q`；两个互补条件用 Fischer–Burmeister 函数光滑化：

$$
\phi_\varepsilon(a,b) = \sqrt{a^2+b^2+\varepsilon} - a - b
$$

分别以 `(QM, 进口平价 gap)` 和 `(QE, 出口平价 gap)` 作为 `(a,b)`。未平滑形式（`ε=0`）与非负和互补条件严格等价；代码取 `ε=1e-24`，实际求解的是数值上可忽略的平滑近似（`ab≈ε/2`），并非声称机器精度下完全相等。残差按 `scale_q/scale_p` 做量纲缩放。

**牛顿迭代**：数值 Jacobian（前向差分，步长 `1e-7·max(1,|z_j|)`）+ 线搜索（Armijo 型，兼顾残差 2-范数下降或无穷范数下降），并对对数价格步长做上限 `2.0` 的截断以防跳出。收敛判据 `|F|_∞ < 1e-10`，若最终 `|F|>1e-7` 则抛错。

**精度对比**：每年求解精度 `|F|<1e-10`，**远严于 PATH 默认容差**——这也解释了为何整体复现最大偏差落在 1.7e-07 量级（PATH 侧的收敛残差，而非 Python 侧）。

化简的等价性不是"大致相当"，而是由第 3.4 节的断言**逐变量断言过**：每个被丢弃的方程都是一个 `=E=` 定义式，其左端变量在上游不再出现，因此消去它不损失任何自由度。

---

## 5. 模拟方案（SIM）接口

BASE 之外的方案与 GAMS 的 `SIM1–SIM8.GMS` 做法完全一致：**通过调整外生增长率**实现，不改动任何方程。`run_base` 接受 `growth_overrides`，键是增长率符号名，值是"去掉 SIM 标签后的维度键 → 百分数增长率"：

```python
from casm.simulate import run_base

# 例：2026-2035 年稻谷单产年增长率改为 2%（百分数，单位同 2SIMULATION.XLSM）
overrides = {"AYGR0": {("RICE", str(y)): 2.0 for y in range(2026, 2036)}}
d, cal, m, res = run_base(CASM_DIR, growth_overrides=overrides)
```

可覆盖的增长率（维度同 GAMS，均为百分数/年）：

| 符号 | 含义 | 维度 |
|---|---|---|
| `AYGR0` | 单产增长率 | C×T |
| `AAGR0` | 面积增长率 | C×T |
| `ASMGR0` | 畜产品供给增长率 | C×T |
| `ASUGGR0` | 糖料增长率 | C×T |
| `AFHGR0` | 食用需求增长率 | C×H×T |
| `AFEGR0` | 饲用需求增长率 | CFEED×CLVS×T |
| `APGR0` | 加工需求增长率 | C×T |
| `IOMEALGR0` | 出粕率增长率 | CMEAL×COILSD×T |
| `IOXWGR0` | 损耗率增长率 | C×T |
| `IOSTVGR0` | 库存率增长率 | C×T |
| `PWMGR0` / `PWEGR0` | 国际到岸/离岸价增长率 | C×T |
| `POPHGR0` | 人口增长率 | H×T |
| `INCPCGR0` | 人均收入增长率 | H×T |
| `GDPGR0` | GDP 增长率 | T |
| `EXCHGR0` | 汇率增长率 | BVAR×T（通常键为 `("USD", year)`）|

**递归机制**：`Growth` 类载入 `2SIMULATION.XLSM` 的增长率表，`overrides` 在载入后就地改写对应单元格——与 `SIM1.GMS` 修改 BASE 假设的做法逐字对应。投影循环 `for t in TC`（2026–2035）中，每个外生参数由上一年值乘 `(1+增长率)` 递推，再解当年 MCP。

覆盖接口会校验情景名、符号、键维度，以及商品/年份是否真实存在于 `2SIMULATION.XLSM`；因此拼错的键不会被插入后再由投影循环静默忽略。接口还会拒绝非有限值和 `<= -100%` 的增长率，避免递推的正水平变成零或负数。`MMGR0` 虽被源 GAMS 载入，但 `BASE.GMS` 从未实际应用，因此接口会明确拒绝，而不是静默接受一个无效覆盖。

**返回值**：`run_base` 返回 `(d, cal, m, res)`，其中 `res[name][t]` 存有全部逐年变量（`QX, AC, YC, QM, QE, QDF, QDFH, QDFHPC, QDL, QDS, QDP, QDC, QDO, QDW, STV, QDT, PX, PD, QDFPC` 及 `POPH/INCPC/GDPT`）。`casm.output.Output(...).all_sheets()` 可把任意一次运行整理成与 `3RESULTCOM` 相同的结果表 DataFrame 字典——这正是后续 Web 前端所需的接口。

---

## 6. 校验

分三层核对，全部通过：

**数据层（0DATA / QBA10 平衡检查）**：`casm/data.py` 的平衡表导入与贸易净额化后做 QBA10 平衡检查，与 GAMS **完全一致**——`POTA`（马铃薯）为 −14.7（GAMS 侧同值，属源数据的已知不平衡），其余品种残差 ~1e-12（机器精度）。

**求解层（11 次 MCP 求解）**：基年 2025 + 投影 2026–2035 共 **11 次求解全部收敛**，每年 `|F|<1e-10`；GAMS 侧 `CASM.lst` 同样是 11 次 `MODEL STATUS 1 Optimal`，逐年一一对应。

**结果层（compare.py 逐格比对）**：`compare.py` 对 `3RESULTCOM.XLSX` 的 **53 张结果表逐单元格比对**，**8798 个参考单元格全部一致**，最大偏差 **1.74e-07**（= 求解器收敛容差量级，非模型误差）。参考单元格缺失、结果非有限、参考总数变化或数值超差都会令命令以非零状态退出。

| 层次 | 检查对象 | 结果 |
|---|---|---|
| 数据 | QBA10 平衡检查 | 与 GAMS 一致（POTA −14.7，其余 ~1e-12）|
| 求解 | 11 次 MCP（2025 + 2026–2035）| 全收敛，`|F|<1e-10`；GAMS 11× Optimal |
| 结果 | 53 张表 / 8798 格 | 全部一致，最大偏差 1.74e-07 |

---

## 7. 局限与扩展

- **`base/` 有意只做忠实转写**：不含土地总量约束、空间竞争、省级分解等 GAMS 里没有的机制。这是设计选择——保住与 GAMS 的逐格可对照性，把"更真实"的扩展交给下游模块。
- **国家级、单区域**：全国一个市场，无省际差异、无省际运输。省级需求由 `casm_prov/` 满足。
- **面积响应无地理落点**：面积由对数线性 EAP 响应给出，说不清扩张的土地来自哪里、挤掉了谁。空间竞争由 `grid/` 补上。
- **无总播种面积刚性**：各作物面积独立响应价格，总播种面积不设上限。国家总播种面积约束由 `base_land/` 补上。
- **两处 GAMS 怪癖按原样保留**（§2 的 `EST0` / `YC0('SUGB')`）：是对 GAMS 行为的忠实复刻，若上游修正 GAMS，Python 侧需同步。
- **世界价格外生**：`PWE/PWM` 按外生增长率演化，中国不影响世界价。世界侧内生化由 `casm-world` 联合模型补上。

下游模块与本模块的关系：

| 模块 | 在 `base/` 之上补什么 |
|---|---|
| `base_land/` | 国家级总播种面积约束（AGMEMOD 启发的 `ALIM⊥PLAND`）|
| `grid/` | 四大作物 5 弧分网格空间土地竞争（SPAM+GAEZ）|
| `casm_prov/` | 31 省分解，三级省↔国↔世界联立 |
| `casm-world` | PEATSim 世界模型联合，世界价内生 |

---

## 8. 文件清单

| 文件 | 内容 |
|---|---|
| `casm/gdxxrw.py` | GDXXRW 语义复刻：按 `INDEX` 表读 Excel 区块为带维度键的字典 |
| `casm/data.py` | `0DATA.GMS`：平衡表导入、贸易净额化、QBA10 平衡检查、集合定义 |
| `casm/calib.py` | `1CALIBRATION.GMS`：投入产出系数、动态集合、方程常数项校准 |
| `casm/model.py` | `2MODEL.GMS`：单年 MCP（`forward` 前向映射 + FB 半光滑牛顿求解器 + 结构断言）|
| `casm/simulate.py` | `BASE.GMS`：外生增长率载入（`Growth`）+ 2026–2035 递归循环（`run_base`）+ SIM 覆盖接口 |
| `casm/output.py` | `4OUTPUT.GMS`：结果表、碳排放、膳食能量组织成 3RESULTCOM 版式 |
| `run_base.py` | 命令行入口：求解 BASE 并写出结果（约 13 秒）|
| `compare.py` | 与 GAMS `3RESULTCOM.XLSX` 逐单元格比对（8798 格回归）|
| `README.md` | 快速上手与对应关系概览 |
| `output/3RESULTCOM_PY.XLSX` | 结果工作簿（原模板副本，数值由 Python 写入）|
| `output/results_long.csv` | 长表结果（sheet, row, year, value），便于网站/其他模型读取 |

**依赖**：`numpy pandas openpyxl`（Python ≥3.10）。GAMS 数据目录默认 `/root/data/CASM/CASM20260514`，可用环境变量 `CASM_DIR` 覆盖。**无需安装 GAMS**。

**相关模块**：`base_land/`（国家总播种面积约束）· `grid/`（网格化土地竞争）· `casm_prov/`（省级 CASM）· `casm-world`（中国+世界联合模型）——均以本模块 `base/` 为基准。
