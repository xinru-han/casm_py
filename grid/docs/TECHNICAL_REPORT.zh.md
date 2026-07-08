# CASM 网格化作物土地竞争模块技术报告（grid）

**版本**：2026-07 · **代码**：`/root/data/CASM/casm_py/grid/` · **仓库**：`git@github.com:xinru-han/casm_py.git`（main, commit a54371e）

---

## 1. 背景与问题

CASM Python 版把作物面积交给对数线性的国家级供给方程。即便加上 `base_land/` 的国家级总耕地约束（本模块继承之），仍留有一个空间层面的缺口：

> **一种作物的面积扩大，说不清扩张的土地来自哪些地区、挤掉了谁；作物也没有"优势区/劣势区"之分——在任何地方扩张的难度都一样。**

现实中并非如此：黑龙江扩大豆挤的是本地玉米，黄淮海扩大豆挤的是小麦；一种作物在其 GAEZ 适宜性高的优势区夺地容易，在劣势区夺不过别人。本模块把这条**地理竞争逻辑**引入 CASM：将部分作物"网格化"，让面积扩张成为一个个网格里对固定耕地的竞争。

**范围界定**（经与用户确认）：网格化**仅限四大作物**——水稻、小麦、玉米、大豆（GAEZ 适宜性本地只缓存了这四种），其余 11 种作物仍走 CASM 国家级 EAP 响应；耦合方式采用**双向内生均衡**（价格↔面积联立，而非单向情景注入）。

---

## 2. 数据

| 数据集 | 用途 | 来源 |
|---|---|---|
| SPAM2020 V2r2 physical area | 每格四作物基年占地 `A0(k,c)`、格内耕地 `L_k` | Harvard Dataverse（用户放于本地 `/root/data/数据/SPAM2020/`）|
| GAEZ v4 Theme4 `yx`（可获产量）/`si`（适宜度） | 每格作物生产力 / 比较优势信号 | FAO GAEZ（本地缓存 rcw/whe/mze/soy 四作物）|
| Natural Earth admin-0 / admin-1 | 中国掩膜 + 网格→省份归属（32 省） | naturalearthdata.com |

**对齐**：SPAM 与 GAEZ 同为 5 弧分全球栅格（2160×4320, EPSG:4326，-180..180 / -90..90），逐格对齐无需重采样。`build_grid.py` 裁出中国含四作物的 **75,836 个网格**（约 9 km 分辨率），四作物合计占地 **75.4 Mha**，存 `griddata/china_grid.npz`（约 2 MB，随仓库提交，用户无需重新下载 SPAM）。

**SPAM 版本自适应**：`build_grid.py` 默认用 SPAM2020，找不到时自动回落 SPAM2010（`SPAM_DIR` 环境变量可覆盖）；文件名用 glob 匹配，`spam2020V2r2_..._A_MAIZ_A.tif` 与 `spam2010V2r0_..._A_MAIZ_A.tif` 两种命名都能识别。

**工程说明**：rasterio 经腾讯镜像装成功，但 shapely 在所有镜像均装不上；改用 `rasterio.features.rasterize` 直接吃 GeoJSON dict 生成中国掩膜与省份栅格，绕开 shapely 依赖。

---

## 3. 机制：格内 logit 土地竞争

每个网格 k 持有一块**固定**耕地 `L_k`（SPAM 现状，四作物占地之和）。这块地按 logit 在四作物间分配，确定项为**单位面积期望收益指数**：

$$
u(k,c) = \underbrace{\frac{yx(k,c)}{\bar{yx}_c}}_{\text{相对适宜度}} \cdot \underbrace{\frac{PX_c\,(1+\text{premium}_c)}{PX0_c}}_{\text{相对价格}}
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
| `θ_c` | 收益对份额的敏感度 | 使**全国自价格面积弹性 = CASM 的 `EAP(c,c)`** |
| `κ_c = AC0_c / P0_c` | 播种/物理面积比（复种强度） | 直接由基年数据算得，四作物为 **[1.594, 1.562, 1.364, 1.123]** |
| `yx/ȳx` | 相对适宜度 | 令扩张集中于优势区；产量/气候冲击可重配土地 |
| `premium_c` | 每作物生产者支持溢价（如目标价格补贴） | 政策杠杆，农户按 `PX·(1+premium)` 配地 |

**关键性质**：跨作物弹性和地理上限**不外生设定，而是内生涌现**——某作物提价，会在共享网格里把地从邻作物手中夺走，且在自身 GAEZ 产量高的格夺得多。这正是所需的"优势区竞争力强、劣势区竞争不过"逻辑，且完全由数据（SPAM 现状 + GAEZ 适宜性）决定，无需人工设定任何交叉弹性。

---

## 4. 与 MCP 的耦合：双向内生均衡

映射 `PX → AC` 是**闭式且可微**的（logit 加权求和）。因此可直接嵌入 `Model.forward`：在国家级面积算完后，四作物的 `AC` 用 `grid.national_area(PX)` 替换。

关键在于——**MCP 的未知数不变（仍只有 PX）**：网格是一个大型的空间面积供给函数，均衡价格令全国需求匹配这一受地理约束的供给。价格与面积在半光滑牛顿迭代中反复联立，直至一致，实现**双向内生均衡**，而非把外生面积单向塞进模型。这是相对"情景注入"式做法的本质优势：政策冲击（如大豆溢价）→ 面积空间重配 → 产量变化 → 价格调整 → 再影响面积，形成完整反馈环。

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

---

## 6. 验证结果（SPAM2020 V2r2）

**回归**：`use_grid=False` 与 GAMS 全部 8798 格一致；网格基线基年面积**精确复现 CASM `AC0`（相对误差 0）**，四作物自价格弹性精确等于 EAP(c,c)（0.20 / 0.30 / 0.39 / 0.29）。

**跨作物竞争内生涌现**（未外生设定任何交叉弹性，全部来自网格地理重叠）：玉米价 +10% → 全国玉米面积上升、挤出小麦/大豆/水稻，幅度随地理重叠度排序。

**大豆振兴情景**（+25% 生产者支持）：
- 全国大豆面积 **+6.3%（+67.2 万公顷）**，主要挤占玉米（−43.8）与小麦（−17.6）；
- **空间落点**：**黑龙江增豆最多（+23.6 万公顷，几乎全部挤玉米 −20.1）**，安徽/河南挤小麦，内蒙古/四川挤玉米，湖北挤水稻——与真实的东北大豆-玉米轮作竞争、黄淮海麦豆竞争完全一致；
- 扩张集中度：约 **16%** 的大豆扩张落在 GAEZ 适宜性最高的前 10% 网格，验证"优势区优先"。

**数据版本敏感性**：SPAM2020 相比 2010，玉米占地明显扩大（**3295 vs 2651 万公顷**），反映 2010→2020 中国玉米的实际扩张；κ 相应重标定。切到 2020 后大豆情景多出内蒙古这一真实的豆-玉前沿。

**收敛**：三情景全 11 年 `|F|<1e-10`；grid 运行约 100 秒/次。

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
- 网格土地只在四作物间重配，格内**其他耕地占地固定**（不参与竞争）。
- `entry=0`（默认）时作物不进入基年未种植的网格 → 基年精确复现；`grid_kwargs={"entry":1e-3}` 可按适宜度让作物少量进入空格（放松地理刚性）。
- 适宜性用 GAEZ 历史基线（1981–2010, 雨养, 高投入）；换未来气候情景层即可做**气候变化下的土地重配**分析。
- 网格约束是四作物间的相对配置，其"总量刚性"来自 SPAM 现状耕地；与 `base_land/` 的国家总耕地约束是互补的两层（前者管空间去向，后者管全国总量）。

---

## 9. 改动清单（相对 base_land/）

| 文件 | 改动 |
|---|---|
| `build_grid.py` | 新增：SPAM+GAEZ+省界 → `griddata/china_grid.npz`（SPAM2020 自适应、glob 匹配、all_spam_codes 汇总全耕地）|
| `casm/gridalloc.py` | 新增：`GridAllocator`（logit 空间土地竞争，b/θ/κ 校准 + premium 政策杠杆）|
| `casm/model.py` | `attach_grid()`；`forward()` 对四作物用网格面积替换 EAP 响应 |
| `casm/simulate.py` | `run_base(..., use_grid=, grid_kwargs=)` |
| `run_grid.py` | 新增：NAT/GRID/大豆情景三跑对比与空间输出 |
| `griddata/china_grid.npz` | 新增：75,836 格预构建数据（随仓库提交）|

**相关模块**：`base_land/`（国家级总耕地约束，本模块的国家级基础）· `base/`（CASM Python 基准）· `casm_prov/`（省级 CASM）
