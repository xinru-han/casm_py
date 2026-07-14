# base_land — CASM 基准模型 + AGMEMOD 启发的总播种面积约束

`base/` 的复制版（原文件未改动），在 MCP 均衡系统中加入总播种面积
约束。约束思想取自 AGMEMOD 模型
（`/root/data/CASM/AGMEMOD/MODEL/Submodel/Baseline/Equations_XX.gms`）：

- AGMEMOD 将总土地 `TL_AHA` 外生固定，经 `UAA = TL - AF - XL`、
  `AL = AL_ASH × UAA` 等恒等式逐层分解，各作物面积通过"份额之和恒等于 1 +
  份额随相对期望收益(EGA)响应"实现软竞争闭合；
- AGMEMOD **没有水资源约束**（全部 water/irrigat 词条均为淡水鱼产品），
  因此这里只引入土地约束。

## 数学形式

CASM 的面积供给方程是对数线性形式而非份额形式，故用一对互补条件表达同一
闭合机制（每年新增 1 个未知数）：

```
LANDEQ(t):  ALIM(t) - Σc AC(c,t) ≥ 0   ⊥   PLAND(t) ≥ 0
AC(c,t) = AA(c,t) · exp( Σcp EAP(c,cp)·log PX(cp,t) − ELND(c)·log(1+PLAND(t)) )
```

- `ALIM(t)`：外生总播种面积上限（万公顷）；这是播种面积口径，受复种影响，
  不能直接解释为物理耕地面积或法定“耕地红线”；
- `PLAND(t)`：无量纲土地稀缺/租值指数，约束不触发时为 0，此时模型与
  `base/` 数值完全一致；
- `ELND(c)`：面积对土地租值的弹性，默认取自价格供给弹性 `EAP(c,c)`
  （下限 0.05）——租值等价于按比例抬高土地成本，弹性大的作物退地更多。

求解仍用 Fischer–Burmeister 半光滑牛顿法，土地互补条件与 QM/QE 一样进入
FB 残差，收敛 |F| < 1e-10。

## 使用

```bash
python3 run_base.py            # 无约束基线（= base/，与GAMS 8798格一致）
python3 compare.py             # 与 GAMS 3RESULTCOM 逐格比对
python3 run_land.py            # 常数上限：ALIM=2025年总播种面积17548.7万公顷
python3 run_land.py --alim 17000   # 自定义上限
```

编程接口：

```python
from casm.simulate import run_base
from casm.data import Data
from casm.land import red_line, linear_path

inputs = Data(CASM_DIR)
limits = red_line(inputs)  # 或 linear_path(inputs, 17000)
d, cal, m, res = run_base(CASM_DIR, land_limit=limits)
res["PLAND"][t]   # 稀缺指数；res["TAC"][t] 总播种面积；res["ALIM"][t] 上限
```

`land_limit` 中未列出的年份不加约束，默认（不传）完全等价于 `base/`。

## 验证结果（2026-07）

- 回归：无约束运行 `compare.py` 与 GAMS 全部 8798 单元格一致（max|d|≈2e-7）；
  松弛 ALIM 时 PLAND=0，实体量/价格与无约束解在数值容差内一致。
- 常数上限情景：基线总面积 2035 年增至 17755 万公顷；加约束后各年精确压在
  17548.7，PLAND 由 0.008(2026) 升至 0.040(2035)；2035 年玉米面积 −1.52%、
  稻谷 −0.78%，与弹性排序一致；贸易品价格被进出口平价锚定不变，贸易固定的
  糖料价格上涨 0.4–0.5%。

## 改动清单（相对 base/）

| 文件 | 改动 |
|---|---|
| `casm/model.py` | `ELND`/`scale_land`；`forward()` 面积方程加租值项；`residual()`/`solve_year()` 增加 PLAND 未知数与 FB 互补条件 |
| `casm/simulate.py` | `run_base(..., land_limit=)`；逐年设 `yp.ALIM`、热启动 `pland0`；结果新增 `PLAND/TAC/ALIM` |
| `casm/land.py` | 新增：`red_line()`、`linear_path()` 构造 ALIM 路径 |
| `run_land.py` | 新增：基线 vs 红线对比运行器，输出 `output/land_results.csv`、`output/land_by_crop.csv` |
