# CASM 土地约束模块技术报告（base_land）

**版本**：2026-07 · **代码**：`/root/data/CASM/casm_py/base_land/` · **仓库**：`git@github.com:xinru-han/casm_py.git`（main, commit 80b1ab6）

---

## 1. 背景与问题

CASM（China Agricultural Sector Model）Python 版是对原 GAMS/PATH 模型的完整转写，把递归动态局部均衡贸易模型（2026–2035）表达为混合互补问题（MCP），用 Fischer–Burmeister 半光滑牛顿法求解，已逐格复现 GAMS 的 `3RESULTCOM.XLSX`（8798 个单元格一致）。

原模型的一个结构性缺口是：**总播种面积没有上限**。各作物面积由对数线性供给方程独立决定，价格上行时所有作物面积可同时扩张，加总后的总播种面积可以突破任何耕地现实边界，模型无法回答"多种的地从哪来"。本模块的目标，是在**不改动原始文件**的前提下，把一个总耕地约束引入 CASM Python 版。

约束思想取自同目录下的 **AGMEMOD** 模型。

---

## 2. AGMEMOD 土地闭合的调研结论

AGMEMOD（`/root/data/CASM/AGMEMOD/MODEL/Submodel/Baseline/Equations_XX.gms`）通过一套**层级份额恒等式**实现土地闭合：

1. 总农业用地 `TL_AHA` **外生**给定；
2. 可用农地 `UAA = TL − AF − XL`（扣除林地、其他用地）为恒等式；
3. 各类作物面积 = 份额 × UAA，**所有份额之和恒等于 1**；
4. 份额随各作物**相对期望收益（EGA）**软调整——某作物预期收益高，份额上升，但因份额和为 1，必然挤占其他作物。

这是一种"外生总量 + 份额竞争"的软闭合，没有硬性的线性规划边界。

**关于水资源约束**：经全文核查，AGMEMOD 中 137 处 `water`/`irrigat` 词条**全部属于淡水鱼（freshwater fish）产品口径，模型没有灌溉水量约束**。因此本模块只引入土地约束，与用户预判一致。

---

## 3. 数学表述

CASM 的面积供给是**对数线性**形式而非份额形式，无法直接照搬 AGMEMOD 的份额恒等式。我们把"外生总量 + 竞争"这一相同经济学，用 MCP 中**每年一对互补条件**等价表达：

$$
\text{LANDEQ}(t):\quad \text{ALIM}(t) - \sum_c \text{AC}(c,t) \ \ge\ 0 \quad \perp \quad \text{PLAND}(t)\ \ge\ 0
$$

面积供给方程增加一个**土地租值项**：

$$
\text{AC}(c,t) = \text{AA}(c,t)\cdot\exp\!\Big(\sum_{c'} \text{EAP}(c,c')\log \text{PX}(c',t)\ -\ \text{ELND}(c)\cdot\log\!\big(1+\text{PLAND}(t)\big)\Big)
$$

符号说明：

| 符号 | 含义 | 单位 |
|---|---|---|
| `ALIM(t)` | 外生总播种面积上限（对应 AGMEMOD 外生 TL/UAA） | 万公顷 |
| `PLAND(t)` | 土地影子租值（比例形式）；约束不触发时为 0 | 无量纲 |
| `AC(c,t)` | 作物 c 的播种面积 | 万公顷 |
| `EAP(c,c')` | 面积对价格的（交叉）供给弹性 | — |
| `ELND(c)` | 面积对土地租值的弹性，默认 = 自价格弹性 `EAP(c,c)`，下限 0.05 | — |

**经济学解释**：影子租值 `PLAND` 等价于对所有作物按比例抬高的土地使用成本。当总面积触到上限，`PLAND` 上升，通过租值项压低各作物面积，直到加总恰好落入 `ALIM`。弹性 `ELND` 大的作物退地更多——这正是 AGMEMOD 份额竞争的对数线性等价。约束松弛（`ALIM=None` 或余量充足）时 `PLAND=0`，模型与 `base/` **数值完全一致**。

---

## 4. 实现

在原 `base/` 的复制版 `base_land/` 上改动，涉及 4 处：

| 文件 | 改动 |
|---|---|
| `casm/model.py` | `forward()` 增加 `pland` 入参与租值项；`residual()`/`solve_year()` 在有约束年份增加 1 个 PLAND 未知数，用 FB 残差 `F[-1]=fb(pland, gapL)` 表达 LANDEQ，其中 `gapL=(ALIM−ΣAC)/scale_land`；`ELND` 由自价格弹性构造（下限 0.05） |
| `casm/simulate.py` | `run_base(..., land_limit=None)`；逐年 `yp.ALIM=land_limit.get(t)`，用上一年 `PLAND` 热启动；结果存 `PLAND/TAC/ALIM` |
| `casm/land.py` | **新增**：`red_line(d, level, start)` 构造耕地红线路径、`linear_path(d, end, start)` 构造线性收紧路径 |
| `run_land.py` | **新增**：基线 vs 红线对比驱动脚本，输出逐年总量与逐作物结果 CSV |

**求解细节**：土地互补条件与进出口的 QM/QE 互补条件一样进入统一的 Fischer–Burmeister 残差向量，由同一个半光滑牛顿法（数值雅可比 + 线搜索）联立求解，收敛判据 `|F|<1e-10`。有约束年份的 PLAND 用前一年解热启动，保证递归动态各年平滑。

**接口**：

```python
from casm.simulate import run_base
from casm.land import red_line, linear_path

# 红线情景：总面积压在基年（2025）水平
d, cal, m, res = run_base(CASM_DIR, land_limit=red_line(d))
# 或自定义：逐年上限字典
res = run_base(CASM_DIR, land_limit={"2030": 17500, "2035": 17000})
# 或线性收紧到 17000 万公顷
res = run_base(CASM_DIR, land_limit=linear_path(d, 17000))

res["PLAND"][t]   # 影子租值
res["TAC"][t]     # 约束后总播种面积
res["ALIM"][t]    # 当年上限
```

`land_limit` 中未列出的年份不加约束；不传该参数时与 `base/` 完全等价。

---

## 5. 验证结果

**回归（无约束）**：
- 不传 `land_limit` 运行 `compare.py`，与 GAMS 全部 **8798 个单元格一致**（max|Δ|≈2e-7），且与 `base/` 逐位相同。
- 传入**松弛**的 `ALIM`（大于自然总面积）时 `PLAND=0`，结果与无约束逐位一致——确认约束在不该触发时不产生任何数值扰动。

**耕地红线情景**（`ALIM = 17548.7` 万公顷 = 2025 年基年总播种面积，全投影期恒定）：
- 基线（无约束）总播种面积到 2035 年自然增长至约 **17755 万公顷**；
- 加约束后各年**精确压线**在 17548.7；
- 影子租值 `PLAND` 由 2026 年的 **0.008** 升至 2035 年的 **0.040**，随约束趋紧单调上升；
- 退地结构与弹性排序一致：2035 年**玉米 −1.52%、稻谷 −0.78%**（弹性大的作物退地多）；
- 价格传导：可贸易品的国内价格被进出口平价（`PWE·EXCH·(1−MARGWE)` / `PWM·EXCH·(1+MARGWM)`）**锚定不变**，土地竞争的压力转移到贸易受限、由国内供求决定价格的品种（如糖料价格小幅 **+0.4~0.5%**）；
- 三情景（基线/红线/线性）全 11 年均收敛 `|F|<1e-10`。

---

## 6. 局限与扩展

- 约束是**单一全国总量**，未做分省或分地类（水田/旱地）拆分。分省版可结合省级 CASM（`casm_prov/`）实现。
- 空间上"多种的地从哪来"仍无法回答——这正是 `grid/` 网格化竞争模块要解决的问题（本约束是其国家级基础，见 `grid/` 报告）。
- `ELND` 默认取自价格弹性，是一个合理但可替换的假设；若有独立估计的土地供给弹性可直接注入。
- 未包含灌溉水量约束（AGMEMOD 本身也没有）；若需水土联合约束，可仿此再加一对互补条件。

---

## 7. 文件清单

```
base_land/
├── casm/
│   ├── model.py       # forward/residual/solve_year 加 PLAND 与租值项
│   ├── simulate.py    # run_base(land_limit=...)
│   └── land.py        # 新增：red_line / linear_path 路径构造
├── run_land.py        # 新增：基线 vs 红线对比
├── compare.py         # 无约束回归（与 GAMS 3RESULTCOM 逐格比对）
├── README.md
├── docs/
│   ├── TECHNICAL_REPORT.zh.md   # 本文件
│   └── TECHNICAL_REPORT.en.md
└── output/
    ├── land_results.csv   # 逐年 TAC/ALIM/PLAND
    └── land_by_crop.csv   # 逐作物面积与价格，两情景对比
```

**相关模块**：`base/`（CASM Python 基准）· `grid/`（网格化作物竞争，本约束的空间化延伸）· `casm_prov/`（省级 CASM）
