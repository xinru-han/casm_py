# grid — CASM + 网格化作物土地竞争（SPAM + GAEZ）

`base_land/` 的扩展版（继承其国家级土地约束，原 `base/`、`base_land/` 均未
改动）。解决 CASM 一个核心缺陷：**国家层面积供给可无限增长，且说不清扩张的
土地来自哪些地区、挤掉了谁**。

做法：把水稻、小麦、玉米、大豆四种作物（GAEZ 适宜性有本地缓存的四大作物）
的国家面积供给，替换为在中国 **5 弧分网格（约 9 km）** 上的空间土地分配。每个
网格的耕地总量固定（SPAM 现状），四种作物在格内竞争这块地；一种作物要扩张，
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
u(k,c)  = ( yx(k,c) / ȳx_c ) · ( PX_c·(1+premium_c) / PX0_c )     相对收益指数
s(k,c)  = b(k,c)·exp(θ_c·u(k,c)) / Σ_c' b(k,c')·exp(θ_c'·u(k,c'))  格内份额
P_c(PX) = Σ_k L_k·s(k,c)                                          全国物理面积
AC_c(PX)= κ_c·P_c(PX)                                             全国播种面积(CASM)
```

- `b(k,c)`：校准使基年价格下份额精确复现 SPAM 现状分布 → 全国面积 = CASM 基年
  `AC0`（机器精度）；
- `θ_c`：校准使**全国自价格面积弹性 = CASM 的 EAP(c,c)**；跨作物弹性与地理上限
  则内生涌现——某作物提价会在共享网格里把地从邻作物夺走，且在自身 GAEZ 产量高的
  格夺得多；
- `κ_c = AC0_c/P0_c`：播种/物理面积比（复种强度，1.2–1.7）；
- `yx/ȳx` 即相对适宜度，令扩张集中于优势区，也让产量/气候冲击能重新配置土地；
- `premium_c`：每作物生产者支持溢价（如目标价格补贴），农户按 PX·(1+premium)
  配地——政策杠杆。

映射 PX→AC 为闭式可微，直接嵌入 `Model.forward`，**MCP 未知数不变（仍只有
PX）**：网格是一个大型空间面积供给函数，均衡价格令全国需求匹配这一受地理约束的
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
  CASM `AC0`（相对误差 0），四作物自价格弹性精确等于 EAP(c,c)。
- **跨作物竞争内生涌现**（未外生设定任何跨弹性，全部来自网格地理重叠）：玉米价
  +10% → 全国玉米面积上升、挤出小麦/大豆/水稻，幅度随地理重叠度排序。
- **大豆振兴情景**（+25% 支持）：全国大豆面积 +6.3%（+67.2 万公顷），主要挤占
  玉米（−43.8）与小麦（−17.6）。**空间落点**：黑龙江增豆最多（+23.6 万公顷，
  几乎全部挤玉米 −20.1），安徽/河南挤小麦，内蒙古/四川挤玉米，湖北挤水稻——与
  真实的东北大豆-玉米轮作竞争、黄淮海麦豆竞争一致。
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
- 网格土地只在四作物间重配，其余作物占地固定（格内其它耕地不参与竞争）。
- `entry=0`（默认）时作物不进入基年未种植的网格；`grid_kwargs={"entry":1e-3}`
  可按适宜度让作物少量进入空格。
- 适宜性用 GAEZ 历史基线（1981–2010, 雨养, 高投入）；换未来气候情景层即可做
  气候变化下的土地重配分析。

## 改动清单（相对 base_land/）

| 文件 | 改动 |
|---|---|
| `build_grid.py` | 新增：SPAM+GAEZ+省界→`griddata/china_grid.npz` |
| `casm/gridalloc.py` | 新增：`GridAllocator`（logit 空间土地竞争，校准+premium）|
| `casm/model.py` | `attach_grid()`；`forward()` 对四作物用网格面积替换 EAP 响应 |
| `casm/simulate.py` | `run_base(..., use_grid=, grid_kwargs=)` |
| `run_grid.py` | 新增：NAT/GRID/大豆情景三跑对比与空间输出 |
