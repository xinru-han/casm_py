# grid — CASM + 网格化作物土地竞争（SPAM + GAEZ）

代码由 `base_land/` 分支扩展而来（原 `base/`、`base_land/` 均未改动），但网格
模式与全国 `land_limit` 目前不能同时启用，原因见“局限与扩展”。本模块处理 CASM
的一个空间缺口：**国家层面积供给说不清扩张的
土地来自哪些地区、挤掉了谁**。

做法：把水稻、小麦、玉米、大豆四种作物（GAEZ 适宜性有本地缓存的四大作物）
的国家面积供给，替换为在中国 **5 弧分网格（约 9 km）** 上的空间土地分配。每个
网格中这四种作物的物理占地总量固定（SPAM 现状），四种作物在格内竞争这块地；一种作物要扩张，
就得在一个个网格里把地从竞争对手手里夺过来，而它在 GAEZ 适宜性（可获产量）高
的"优势区"夺地更快、在劣势区竞争不过——正是所需的地理逻辑。

## 数据

| 数据集 | 用途 | 来源 |
|---|---|---|
| SPAM2020 V2r2 physical area | 每格四作物基年占地 `A0(k,c)`、格内耕地 `L_k` | Harvard Dataverse doi:10.7910/DVN/SWPENT（本地 `/root/data/数据/SPAM2020/`）|
| GAEZ v4 Theme4 `yx`(可获产量)/`si`(适宜度) | 每格作物生产力/比较优势 | FAO GAEZ（本地缓存，水稻rcw/小麦whe/玉米mze/大豆soy）|
| Natural Earth admin-1 | 网格→省份归属（32 省） | naturalearthdata.com |

SPAM 与 GAEZ 同为 5 弧分全球栅格（2160×4320, EPSG:4326），逐格对齐无需重采样。
`build_grid.py` 裁出中国 75,836 个含四作物的网格，存 `griddata/china_grid.npz`
（约 2 MB，已随仓库提交，无需重新下载 SPAM）。默认用 SPAM2020，找不到时回落
SPAM2010（`SPAM_DIR` 环境变量可覆盖；文件名两种命名都能识别）。

## 机制

每格 k 的四作物 logit 土地份额（Σ_c s=1），确定项为单位面积期望收益：

```
q_c     = [PX_c·(1+premium_c)/PX0_c] / GM_c[PX_c·(1+premium_c)/PX0_c]
u(k,c)  = ( yx(k,c) / ȳx_c ) · q_c                                 相对收益指数
s(k,c)  = b(k,c)·exp(θ_c·u(k,c)) / Σ_c' b(k,c')·exp(θ_c'·u(k,c'))  格内份额
P_c(PX) = Σ_k L_k·s(k,c)                                          全国物理面积
AC_c(PX)= κ_c·P_c(PX)                                             全国播种面积(CASM)
```

- `b(k,c)`：校准使基年价格下份额精确复现 SPAM 现状分布 → 全国面积 = CASM 基年
  `AC0`（机器精度）；
- `θ_c`：四作物联立校准，使**全国自价格面积弹性 = CASM 的 EAP(c,c)**；几何均价
  归一化保证四种价格同比例变化时配地不变（价格零次齐次）。跨作物弹性与地理上限
  则内生涌现——某作物提价会在共享网格里把地从邻作物夺走，且在自身 GAEZ 产量高的
  格夺得多；
- `κ_c = AC0_c/P0_c`：播种/物理面积比（复种强度，1.2–1.7）；
- `yx/ȳx` 即相对适宜度，令扩张集中于优势区，也让产量/气候冲击能重新配置土地；
- `premium_c`：每作物生产者支持溢价（如目标价格补贴），农户按 PX·(1+premium)
  配地——政策杠杆。

映射 PX→AC 为闭式可微，直接嵌入 `Model.forward`，**MCP 未知量组不变（仍为
PX、QM、QE）**：网格是一个大型空间面积供给函数，均衡价格令全国需求匹配这一受地理约束的
供给，实现**双向内生均衡**（四作物面积←→价格反复迭代至一致）。

## 使用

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
m.grid.cell_area(res["PX"]["2035"][m.i_grid])   # 逐格各作物面积(万公顷)
```

`use_grid=False`（默认）时完全等价于 `base_land/`。

## 验证结果（2026-07，SPAM2020 V2r2）

- **回归**：`use_grid=False` 与 GAMS 全部 8798 格一致；网格基线基年面积精确复现
  CASM `AC0`（绝对误差 0），四作物自价格弹性的有限差分误差小于 `6.4e-9`。
  四价共同乘 `1e-9` 至 `1e9` 不改变面积；逐格面积汇总到全国的误差小于
  `8.1e-11` 万公顷，单作物价格放大 `1e9` 时 softmax 仍为有限值且份额和为 1。
- **弹性边界**：完整 4×4 网格弹性矩阵不以国家 EAP 子矩阵为校准目标；实测最大
  元素差为 `0.361`。这是固定四作物池与空间重叠产生的替代结构，不应解释为复现
  国家方程的全部交叉弹性。
- **跨作物竞争内生涌现**（未外生设定任何跨弹性，全部来自网格地理重叠）：玉米价
  +10% → 全国玉米面积上升、挤出小麦/大豆/水稻，幅度随地理重叠度排序。
- **大豆振兴情景**（+25% 支持）：全国大豆面积 +7.0%（+72.3 万公顷），玉米
  减少 126.3 万公顷；小麦和水稻分别增加 39.2 和 5.0 万公顷。**空间落点**：
  黑龙江增豆最多（+24.48 万公顷，玉米 −33.31），其后为安徽、四川、河南、
  内蒙古和湖北。适宜性最高 10% 网格承接约 15% 的正向大豆扩张。
- 三情景全 11 年收敛 |F|<1e-10。SPAM2020 相比 2010 玉米占地明显扩大（3295 vs
  2651 万公顷），反映 2010→2020 中国玉米实际扩张。

## 输出（output/）

| 文件 | 内容 |
|---|---|
| `grid_national.csv` | 逐年四作物全国面积：NAT / GRID / 大豆情景 |
| `grid_by_province.csv` | 末年各省四作物面积及情景增减（可制省级专题图）|
| `grid_by_cell.csv` | 末年逐格（经纬度+省）四作物面积 GRID vs 情景（可制栅格地图）|

## 局限与扩展

- 仅四大作物网格化（GAEZ 适宜性只缓存了这四种）；其余 11 作物仍走 CASM 国家层
  EAP 响应。若能下载更多 GAEZ 作物层，`CROPS` 字典即可扩展。
- `L_k` 只是四作物基年物理面积之和，不是网格全部耕地；其余作物没有空间占地层，
  仍可在国家 EAP 方程中扩张而不与四作物竞争，因此这是部分土地市场。
- `entry=0`（默认）时作物不进入基年未种植的网格；`grid_kwargs={"entry":1e-3}`
  可按适宜度让作物少量进入空格。
- GAEZ `yx` 只进入土地份额效用，不会改写 CASM 的国家单产 `YC`；未来气候层若要
  同时影响产量，需要另加网格单产聚合。SPAM2020 空间基准与 CASM 2025 基年也有
  时间口径差，当前通过 `κ` 只校准全国面积。
- `use_grid=True` 与 `land_limit` 会明确报错。四作物池没有休耕/池外用途，现有
  `PLAND` 无法一致地压缩其物理面积；需要先加入 outside/fallow 选项再联合闭合。
- 份额用 log-space 稳定 softmax 计算；输入会检查价格、支持率、网格数组与基年面积
  守恒。省级汇总含 `UNASSIGNED` 行，避免边界网格在全国-分省汇总中丢失。

## 改动清单（相对 base_land/）

| 文件 | 改动 |
|---|---|
| `build_grid.py` | 新增：SPAM+GAEZ+省界→`griddata/china_grid.npz` |
| `casm/gridalloc.py` | 新增：`GridAllocator`（logit 空间土地竞争，校准+premium）|
| `casm/model.py` | `attach_grid()`；`forward()` 对四作物用网格面积替换 EAP 响应 |
| `casm/simulate.py` | `run_base(..., use_grid=, grid_kwargs=)` |
| `run_grid.py` | 新增：NAT/GRID/大豆情景三跑对比与空间输出 |
