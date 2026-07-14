# CASM 网格化作物土地竞争模块技术报告（grid）

**版本**：2026-07 · **代码**：`/root/data/CASM/casm_py/grid/` · **仓库**：`git@github.com:xinru-han/casm_py.git`

---

## 1. 背景与问题

CASM Python 版把作物面积交给对数线性的国家级供给方程。本模块从 `base_land/` 分支扩展而来，但网格模式与全国 `land_limit` 当前互斥，原因见第 8 节。模型仍留有一个空间层面的缺口：

> **一种作物的面积扩大，说不清扩张的土地来自哪些地区、挤掉了谁；作物也没有"优势区/劣势区"之分——在任何地方扩张的难度都一样。**

现实中并非如此：黑龙江扩大豆挤的是本地玉米，黄淮海扩大豆挤的是小麦；一种作物在其 GAEZ 适宜性高的优势区夺地容易，在劣势区夺不过别人。本模块把这条**地理竞争逻辑**引入 CASM：将部分作物"网格化"，让面积扩张成为一个个网格里对固定耕地的竞争。

**范围界定**（经与用户确认）：网格化**仅限四大作物**——水稻、小麦、玉米、大豆（GAEZ 适宜性本地只缓存了这四种），其余 11 种作物仍走 CASM 国家级 EAP 响应；耦合方式采用**双向内生均衡**（价格↔面积联立，而非单向情景注入）。

---

## 2. 数据

| 数据集 | 用途 | 来源 |
|---|---|---|
| SPAM2020 V2r2 physical area | 每格四作物基年占地 `A0(k,c)`；`L_k` 是四者之和，并非全部耕地 | Harvard Dataverse（用户放于本地 `/root/data/数据/SPAM2020/`）|
| GAEZ v4 Theme4 `yx`（可获产量）/`si`（适宜度） | 每格作物生产力 / 比较优势信号 | FAO GAEZ（本地缓存 rcw/whe/mze/soy 四作物）|
| Natural Earth admin-0 / admin-1 | 中国掩膜 + 网格→省份归属（32 省） | naturalearthdata.com |

**对齐**：SPAM 与 GAEZ 同为 5 弧分全球栅格（2160×4320, EPSG:4326，-180..180 / -90..90），逐格对齐无需重采样。`build_grid.py` 裁出中国含四作物的 **75,836 个网格**（约 9 km 分辨率），四作物合计占地 **75.4 Mha**，存 `griddata/china_grid.npz`（约 2 MB，随仓库提交，用户无需重新下载 SPAM）。

**SPAM 版本自适应**：`build_grid.py` 默认用 SPAM2020，找不到时自动回落 SPAM2010（`SPAM_DIR` 环境变量可覆盖）；文件名用 glob 匹配，`spam2020V2r2_..._A_MAIZ_A.tif` 与 `spam2010V2r0_..._A_MAIZ_A.tif` 两种命名都能识别。

**工程说明**：rasterio 经腾讯镜像装成功，但 shapely 在所有镜像均装不上；改用 `rasterio.features.rasterize` 直接吃 GeoJSON dict 生成中国掩膜与省份栅格，绕开 shapely 依赖。

---

## 3. 机制：格内 logit 土地竞争

每个网格 k 持有一块**固定的四作物物理占地** `L_k`（四种 SPAM 面积之和）。这块地按 logit 在四作物间分配，确定项为**相对毛收益信号**（价格 × 可获产量指数，不含显式成本项）：

$$
q_c = \frac{PX_c(1+\text{premium}_c)/PX0_c}{\operatorname{GM}_{c'}[PX_{c'}(1+\text{premium}_{c'})/PX0_{c'}]},
\qquad
u(k,c) = \underbrace{\frac{yx(k,c)}{\bar{yx}_c}}_{\text{相对适宜度}} \cdot q_c
$$

$$
s(k,c) = \frac{b(k,c)\,\exp\!\big(\theta_c\, u(k,c)\big)}{\sum_{c'} b(k,c')\,\exp\!\big(\theta_{c'}\, u(k,c')\big)}, \qquad \sum_c s(k,c)=1
$$

$$
P_c(PX) = \sum_k L_k\, s(k,c) \quad\text{(全国物理面积)}, \qquad AC_c(PX) = \kappa_c\, P_c(PX) \quad\text{(全国播种面积, CASM 口径)}
$$

参数与校准：

| 参数 | 含义 | 校准目标 |
|---|---|---|
| `b(k,c)` | 格内作物基础偏好 | 使基年价格下份额**精确复现 SPAM 现状分布** → `P_c` = SPAM 面积、`AC_c` = CASM 基年 `AC0`（机器精度） |
| `θ_c` | 收益对份额的敏感度 | 四参数联立校准，使**全国自价格面积弹性 = CASM 的 `EAP(c,c)`** |
| `κ_c = AC0_c / P0_c` | 播种/物理面积比（复种强度） | 直接由基年数据算得，四作物为 **[1.594, 1.562, 1.364, 1.123]** |
| `yx/ȳx` | 相对适宜度 | 令扩张集中于优势区；产量/气候冲击可重配土地 |
| `premium_c` | 每作物生产者支持溢价（如目标价格补贴） | 政策杠杆，农户按 `PX·(1+premium)` 配地 |

**关键性质**：有效价格比除以四作物几何均值，使配地对价格零次齐次：四价同比例变化时所有份额不变。四个 `θ` 在该归一化下联立求解，保留四个目标自价格弹性。跨作物弹性**不拟合 CASM 的 EAP 子矩阵**，而由份额加总与网格重叠内生形成——某作物相对提价，会在共享网格里从邻作物夺地，且在自身 GAEZ 产量高的格夺得多。

---

## 4. 与 MCP 的耦合：双向内生均衡

映射 `PX → AC` 是**闭式且可微**的（logit 加权求和）。因此可直接嵌入 `Model.forward`：在国家级面积算完后，四作物的 `AC` 用 `grid.national_area(PX)` 替换。

关键在于——**MCP 的未知量组不变（`PX`、`QM`、`QE`）**：网格是一个空间面积供给函数，均衡价格令全国需求匹配这一受地理约束的供给。价格与面积在半光滑牛顿迭代中联立至一致，实现**双向内生均衡**，而非单向注入外生面积。政策冲击（如大豆溢价）→ 面积空间重配 → 按 CASM 国家单产计算的产量变化 → 价格/贸易调整 → 再影响面积。GAEZ `yx` 目前只影响配地效用，并未聚合进 `YC`。

代码路径：`model.attach_grid(grid)` 记录四作物在 C 中的下标 `i_grid`；`forward()` 中 `AC[i_grid] = grid.national_area(px[i_grid])`。`simulate.run_base(use_grid=True, grid_kwargs=...)` 负责装配。

---

## 5. 使用

```bash
python3 build_grid.py    # 一次性：SPAM+GAEZ+省界 → griddata/china_grid.npz
python3 compare.py       # 网格关闭时仍与 GAMS 8798 格一致（回归）
python3 run_grid.py                    # 三情景对比：NAT / GRID / 大豆支持
python3 run_grid.py --soy-premium 0.4  # 自定义大豆支持力度
```

编程接口：

```python
from casm.simulate import run_base
# 网格基线
d, cal, m, res = run_base(CASM_DIR, use_grid=True)
# 大豆振兴情景：+25% 支持
d, cal, m, res = run_base(CASM_DIR, use_grid=True,
                          grid_kwargs={"premium": {"SOYS": 0.25}})
m.grid.cell_area(res["PX"]["2035"][m.i_grid])   # 逐格各作物面积（万公顷）
```

`use_grid=False`（默认）时完全等价于 `base_land/`。

`use_grid=True` 与非空 `land_limit` 同时使用会抛出 `ValueError`。四作物固定池没有休耕/池外用途，现有 `PLAND` 无法一致地收缩其物理面积，静默联用会产生错误经济含义。

---

## 6. 验证结果（SPAM2020 V2r2）

**回归与数值检查**：`use_grid=False` 与 GAMS 全部 8798 个参考格一致。网格校准时，基年 CASM `AC0` 的绝对复现误差为 0；中心有限差分得到的四个自价格弹性（0.20 / 0.30 / 0.39 / 0.29）最大误差为 `6.4e-9`。四价共同乘 `1e-9` 至 `1e9` 不改变面积；逐格面积汇总到全国的误差小于 `8.1e-11` 万公顷；任一作物价格放大 `1e9` 后份额仍为有限值且逐格和为 1。

完整 4×4 网格弹性矩阵刻意**不以**国家 EAP 子矩阵为复现目标；实测两者最大逐元素差为 `0.361`。交叉效应是固定四作物池的加总约束和空间重叠所内生出的替代关系，并非分别校准的 CASM 交叉弹性。

**跨作物竞争内生涌现**（未外生设定任何交叉弹性，全部来自网格地理重叠）：玉米价 +10% → 全国玉米面积上升、挤出小麦/大豆/水稻，幅度随地理重叠度排序。

**大豆振兴情景**（+25% 生产者支持）：
- 全国大豆面积 **+7.0%（+72.3 万公顷）**，玉米减少 126.3 万公顷；小麦和水稻分别增加 39.2 和 5.0 万公顷；
- **空间落点**：**黑龙江增豆最多（+24.48 万公顷，玉米 −33.31）**，其后为安徽、四川、河南、内蒙古和湖北；
- 扩张集中度：约 **15%** 的正向大豆扩张落在 GAEZ 适宜性最高的前 10% 网格。GAEZ 仅决定空间分配，不进入 CASM 单产方程，因此该比例是空间落点诊断，不是单产效应。

**数据版本敏感性**：SPAM2020 相比 2010，玉米占地明显扩大（**3295 vs 2651 万公顷**），反映 2010→2020 中国玉米的实际扩张；κ 相应重标定。切到 2020 后大豆情景多出内蒙古这一真实的豆-玉前沿。

**收敛**：三情景全 11 年最大 `|F|=1.01e-11`；完整三情景运行耗时取决于硬件和网格规模。

---

## 7. 输出（output/）

| 文件 | 内容 |
|---|---|
| `grid_national.csv` | 逐年四作物全国面积：NAT / GRID / 大豆情景 |
| `grid_by_province.csv` | 末年各省四作物面积及情景增减（可制省级专题图）|
| `grid_by_cell.csv` | 末年逐格（经纬度+省）四作物面积 GRID vs 情景（可制栅格地图）|

---

## 8. 局限与扩展

- **仅四大作物网格化**（GAEZ 只缓存了这四种）；其余 11 作物仍走 CASM 国家级 EAP 响应。下载更多 GAEZ 作物层后，`CROPS` 字典即可扩展。
- `L_k` 只覆盖四种网格作物；其他作物在这里没有空间占地层，仍通过国家 EAP 方程扩张/收缩且不与该池竞争，因此只是部分土地市场。
- `entry=0`（默认）时作物不进入基年未种植的网格 → 基年精确复现；`grid_kwargs={"entry":1e-3}` 可按适宜度让作物少量进入空格（放松地理刚性）。
- 适宜性用 GAEZ 历史基线（1981–2010, 雨养, 高投入）。替换图层可改变配地，但气候对单产的影响还需新增网格到国家的单产聚合。SPAM2020 也早于 CASM 2025 基年；`κ` 只对齐全国面积，不消除空间年份差。
- 网格模式当前不能与 `land_limit` 联用。联合闭合前需增加 outside/fallow 选项或显式复种强度响应，让全国稀缺指数能压缩四作物物理池。
- 份额用 log-space 稳定 softmax 计算；输入检查价格、支持率、数组维度及 `Σ_c A0(k,c)=L_k`。分省输出含 `UNASSIGNED` 行，避免边界网格从全国-分省核算中丢失。

---

## 9. 改动清单（相对 base_land/）

| 文件 | 改动 |
|---|---|
| `build_grid.py` | 新增：SPAM+GAEZ+省界 → `griddata/china_grid.npz`（优先 SPAM2020/回落、栅格对齐检查、所选网格内全 SPAM 作物诊断量）|
| `casm/gridalloc.py` | 新增：`GridAllocator`（logit 空间土地竞争，b/θ/κ 校准 + premium 政策杠杆）|
| `casm/model.py` | `attach_grid()`；`forward()` 对四作物用网格面积替换 EAP 响应 |
| `casm/simulate.py` | `run_base(..., use_grid=, grid_kwargs=)` |
| `run_grid.py` | 新增：NAT/GRID/大豆情景三跑对比与空间输出 |
| `griddata/china_grid.npz` | 新增：75,836 格预构建数据（随仓库提交）|

**相关模块**：`base_land/`（独立的全国总播种面积闭合）· `base/`（CASM Python 基准）· `casm_prov/`（省级 CASM）
