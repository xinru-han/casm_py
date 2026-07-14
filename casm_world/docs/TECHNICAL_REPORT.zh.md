# CASM-World 全球农业局部均衡联合模型技术报告（casm_world）

**版本**：2026-07 · **代码**：`/root/data/CASM/casm_py/casm_world/` · **仓库**：`git@github.com:xinru-han/casm_py.git`（main）

---

## 1. 背景与目标

CASM Python 版是一个**中国单区**的农业局部均衡模型：给定世界价格作为外生量，求解中国 15 种作物/畜产的国内均衡。这在做纯国内情景时够用，但一旦要回答"中国大豆需求上涨如何传导到巴西/美国的种植面积、进而回抛给中国的进口价"这类**双向溢出**问题，单区模型就无能为力——世界价格被钉死，中国成了世界市场的价格接受者，反馈环断在国境线上。

> **CASM-World 的目标：把中国（CASM）嵌进一个多区世界农业模型，让世界价格内生，中国的产/销/贸易冲击能通过世界市场传导到其他国家、再反馈回中国。**

实现路径（经与用户确认）：不重写世界模型，而是直接采用 USDA ERS 的 **PEATSim**（Partial Equilibrium Agricultural Trade Simulation）作为世界骨架，把**中国区的数据**替换为 CASM 权威平衡表。这样：

- **模型结构/方程 = PEATSim**（常弹性 + 部分调整；净贸易闭合；世界价格出清）；
- **中国数据 = CASM 平衡表**（0DATA.XLSX 的 2022/2023 列）；
- 其余 12 区数据、行为弹性、宏观、关税均来自 PEATSim/SILK 家族更新版工作簿。

纯 Python 实现（依赖 `numpy` 与 `openpyxl`），基期 **2023**，投影 **2024–2035**。代码库自 **SILK Python 移植版**改写而来——PEATSim 是 SILK 的祖先模型，方程与参数结构同源，故 `cw/` 各层与 SILK 移植版一一对应。

---

## 2. 设计与数据规则

| 组成 | 来源 |
|---|---|
| 模型结构/方程 | **PEATSim**（常弹性 + 部分调整；净贸易闭合；世界价格出清）|
| 区域 | PEATSim 的 12 区域 + ROW：美 / 欧盟 / 日 / 加 / 墨 / 巴西 / 阿根廷 / **中国** / 澳 / 新 / 韩 / 印 + 世界其他 |
| 商品 | **31 种**（谷物、油籽 / 油 / 粕、糖、棉、肉、奶及乳制品、生物燃料）|
| **中国数据** | **CASM 平衡表**（0DATA.XLSX 2022/2023 列，权威来源）|
| 其他国家数据 | 世界工作簿 `0model_update20250315.xlsx`（USDA PSD 口径 2022/2023，即 FAO 同期最新；日本在 FAO SUA 中缺失，由此补齐）|
| 行为参数（弹性）| **PEATSim `params.xls`**（13 区域完整弹性体系）|
| 世界价格（基期）| **2023 年实际价格**（PEATSim 自带 `BASPRICE` 为 2010 前旧外推——如 2023 稻米 321 vs 实际 500 USD/t——已用更新版价格表覆盖；弹性仍留 PEATSim 的）|
| 宏观（GDP / 人口 / 汇率）| 更新版 `Macrodata_update20250315.xlsx`（至 2035；PEATSim 自带宏观仅至 2017）|
| 关税 | 更新版 `TariffCuts.xlsx`（含 2025 现势政策）|
| FAO 数据 | SUA / QCL / FBS 批量数据已下载（`/root/data/CASM/fao_data/`），用于交叉核对 |

**区域集**（`cw/data.py:REGIONS`）：`usa e15 jpn can mex brz arg chn aus nzl kor ind + row`。世界工作簿里另有 12 个区域表（rus **pak** ukr tha egy idn irn mys vnm tur phl + 其自带 row），在装配时全部**折叠进 ROW**（`ROW_MEMBERS`），使 CASM-World 的 ROW 成为"除 12 具名区外的全世界"。早期 Python 版漏聚合 Pakistan，现已修复。

**商品集**（`cw/data.py:_sets`）：31 种，顺序为 `ric whe crn ocg | sbs sbo sbm nbs nbo nbm rbs rbo rbm | ddg eth bdi oto | ctn sug sca sbe | bfv prk plm mlk but che ndm fmk wdm oda`——即谷物、大豆/葵籽/菜籽三组"籽-油-粕"、生物燃料+其他油、棉糖甘蔗甜菜、肉奶乳制品。

**单位**：全模型统一为百万吨 / 百万公顷。CASM 的万 t / 万 ha 除以 100；世界工作簿的千吨除以 1000。

---

## 3. 中国数据规则：CASM 覆盖 + ROW 反向吸收

这是 CASM-World 相对纯 PEATSim 的**核心改动**（`cw/data.py:_china_override`），也是用户指定的硬规则：

**（1）中国各商品的生产、消费、贸易一律用 CASM 数据。** 通过 `CASM_MAP` 把 CASM 商品映射到 PEATSim 商品（含口径换算），用 `CASM_QMAP` 把 CASM 的产量 QX0 / 进口 QM0 / 出口 QE0 / 食用 QDF0 / 饲用 QDL0 / 压榨 QDC0 / 面积 AC0 逐项写入中国列；CASM 的种子 QDS0 / 损耗 QDW0 / 其他 QDO0 / 加工 QDP0 归并入"其他用途"（`CASM_OTH`）。

**（2）CASM 与世界工作簿不一致时，产量差额由 ROW 反向吸收**（世界总量不变）：对产量/面积，`ROW = ROW − (CASM新值 − 世界旧值)`；若差额会使 ROW 为负则直接报错，不再静默截零并破坏世界总量。稻米的 0.70 仅用于原粮数量转成品粮，**收获面积不乘 0.70**；修正后中国基期稻米面积为 28.9491 Mha、单产为 4.9957 t/ha。

**（3）贸易差额经世界再平衡机制进入 ROW。** 先算全球净出口误差 `werr = ΣEXP − ΣIMP` 并调整 ROW 毛贸易，再按 ROW 的食/饲/其他/压榨/燃料结构缩放消费。"其他用途"优先作为账户残差；若残差本会为负，则约束其为零并同比缩减正用途。代码随后强制检查所有基期数量非负、逐商品区域物量恒等式和世界贸易平衡。

**（4）CASM 未覆盖的商品，中国部分沿用世界工作簿**：葵籽系（nbs/nbo/nbm）、乳制品细分（but/che/ndm/fmk/wdm/oda）、生物燃料（eth/bdi/ddg）、其他油（oto）——CASM 不跟踪这些，故中国列保留 PSD 值。

**已识别并处理的口径差异**：

| 商品 | 口径冲突 | 处理 |
|---|---|---|
| 稻谷 | CASM 记原粮，PEATSim 记成品粮 | **×0.70 → 成品粮**（与 PSD 一致，数据同源验证）|
| 糖 | CASM 折糖口径 ≈8 Mt vs PEATSim 甘蔗原料口径 ≈105 Mt | **不映射**（`SUGC/SUGB` 留世界工作簿；量级差 13 倍，映射会污染世界糖市）|
| 原奶 | CASM 乳品进口按原奶当量记录且消费记食用；PEATSim 中原奶不可贸易、消费走加工闭合（PROCEQ）| **不映射**（两边产量本就同源一致 41.97 Mt，映射只会破坏加工闭合）|
| 中国种子/损耗/加工需求 | CASM 单列，PEATSim 无对应项 | 归入"其他用途" |

**滞后年（2022）**：当前 CASM 仿真 DataFrame 从 2023 起，但 `0data.xlsx` 原始符号含完整 2022 历史列。数据层现直接读取这些原始符号，并复刻面积换算和进出口净额处理；2023 抽取值与 base 模块 DataFrame 的最大差为 0。滞后年只提供动态 lag，不单独重算 ROW 账户；其期末库存与 2023 期初库存最大差为 `8.88e-16`。

---

## 4. 模块

| 文件 | 内容 |
|---|---|
| `cw/gdxxrw.py` + `cw/xls_reader.py` | Excel / BIFF8 数据读取（纯 Python，自带旧版 .xls 读取器，无需 xlrd / GAMS gdxxrw）|
| `cw/data.py` | 13 区域 RAWDATA 组装、**CASM 中国覆盖 + ROW 吸收**、账户闭合、世界贸易再平衡 |
| `cw/calib.py` | 价格块、PEATSim 弹性（部分调整缩放）、贸易分区（exp2/expz/imp2/impz）、截距校准 |
| `cw/model.py` | 世界价格出清；NETERR 毛贸易边界；带回溯牛顿求解 |
| `cw/simulate.py` | 2024–2035 递归动态（逐年更新宏观/关税/滞后，求解世界价格）|
| `run_baseline.py` | 顶层入口：跑基准 → 输出长表 CSV + 基准检查 |

**4.1 数据层 `cw/data.py`** —— 见第 3 节。产出 `q0`（基年各变量 nI×nR 矩阵）、`NET0`（基年净出口）、`china_diff`（中国 vs 世界工作簿逐项调整，供审计）。

**4.2 校准层 `cw/calib.py`** —— 装配 PEATSim 的价格块参数（关税楔子、运输、加工/饲料价差 FEEDPRFAC、目标价格楔子 TW、TRQ 二段关税 Tm2/Z0）、行为弹性（面积 `yahela`、单产 `yldela`、畜产 `metelap`、压榨 `oilela`、食用 `fodela`+GDP 弹性、饲用 `fedela`、乳制品 `daielap`、库存 `ESTELA`、进出口 `impela/expela`），并把弹性做**部分调整缩放**（滞后项 `LAM_*`）。贸易分区把每个（商品，区域）判入 exp2 / expz / imp2 / impz 四类之一，决定进出口哪端行为、哪端残差。基期世界价格 `PRF0` 由 2023 实际价格设定。

**4.3 模型层 `cw/model.py`** —— 含作物面积×单产、畜产（含饲料成本项 feCost）、油籽压榨→油/粕、乳制品、食用需求、**完整 FEDELA 饲料交叉价格矩阵**、其他用途和库存（`EST(t)=EST(t-1)·(PRFC比)^ESTELA`）。净贸易使用上一求解年的期末库存作为本年期初库存；毛贸易按 GAMS `NETERR` 的闭式 max 规则切换边界，始终保持 `EXP−IMP=NET`。

**4.4 动态层 `cw/simulate.py`** —— 递归：`set_year` 换宏观/汇率/关税，上一年的产/单产/压榨/消费/库存成为本年 lag，`solve_world` 反解本年世界价格，滚动至 2035。

---

## 5. 求解方法

与 SILK 移植版完全相同的**化简策略**：整个世界模型的全局耦合未知量**只有各贸易商品的世界价格 PRF**（约 26 个）。

给定一组世界价格 PRF：

1. **价格块前向展开**（`_prices`）：各区进口平价 `PIM=(1+关税+TRQ)·PRFC+运输+TSMARKUP`、出口价 `PEX=PRFC`（GAMS 基准设 `expSub=0`）、国内价 `PDOM=θ·PEX+(1−θ)·PIM`、消费价 `PCN`、饲料价 `PFE`、生产者价 `PPR`；
2. **供需前向计算**（`_quantities`）：每区的面积/单产/产量、畜产、压榨、乳制品、食用/饲用/其他/库存全部由价格块闭式算出；
3. **净贸易与进出口闭合**（`_trade`）：净出口 `NET=PRD+期初库存−消费−期末库存`，按 exp2/expz/imp2/impz 分区拆成总出口 EXP 与总进口 IMP；
4. **世界出清残差**：`excess(i)=Σ_r EXP(i,r) − Σ_r IMP(i,r)`。

世界市场出清条件

$$
\sum_r EXP(i,r) = \sum_r IMP(i,r) \quad \perp \quad PRF(i), \qquad \forall\ \text{贸易商品 } i
$$

构成一个**方阵系统**（26 个方程、26 个 PRF），用阻尼牛顿法求解：数值雅可比、线性解/最小二乘回退、相对步长上限 50%、价格下界和最多 16 次回溯。毛贸易非负互补已由 `NETERR=max(...)` 分段式解析消元，无需把负残差流量截零。非有限值、回溯失败或迭代耗尽均抛出异常，未收敛年份不会继续递推。

**为何能这样化简**：给定世界价格后，各区的价格块、供需、净贸易全是**前向可算**的闭式函数，没有别的全局耦合——唯一把各区绑在一起的就是"全球出口必须等于全球进口"。于是把上万个区域级方程压缩成只对约 26 个世界价格求解，正是 CASM Python 版"未知量只有 PX"思路在世界层的推广。

---

## 6. 验证

**2023 基准复现**（`model.benchmark` / `run_baseline.py`）：以基期世界价格 `PRF0` + 滞后量前向求解，与基年数据逐项对比——

| 指标 | 最大绝对偏差 |
|---|---|
| 产量 PRD | ~1e-13（机器精度）|
| 消费 CON | ~1e-13 |
| 面积 AREA | ~1e-13 |
| 进口 IMP | ~1e-13 |
| 出口 EXP | ~1e-13 |
| 世界出清 excess | ~1e-13 |
| 毛贸易恒等式 EXP−IMP−NET | 1.42e-14 |

**世界贸易平衡**：ROW 再平衡后，全部 31 商品的最大全球出口−进口残差 **1.42e-14**。

**递归投影 2024–2035**：逐年全部收敛，最大世界出清残差 **6.82e-9**，每年 **4–5 次牛顿迭代**；逐年 `EXP−IMP=NET` 最大偏差 **1.42e-14**，结果全部有限且毛贸易非负。

**中国轨迹（CASM 口径，2023→2035）**：

| 变量 | 2023 | 2035 |
|---|---|---|
| 大豆净进口 | 98.49 Mt | 101.96 Mt |
| 玉米净进口 | 27.12 Mt | 24.82 Mt |
| 小麦净进口 | 11.89 Mt | 28.84 Mt |
| 猪肉产量 | 57.94 Mt | 70.90 Mt |

这些数值是模型的机械基线，并非已由外部展望验证的预测；其净贸易变化会通过内生世界价格传导到其他区域。

---

## 7. 待细化（政策模拟前）

当前版本已达到**基准可复现、逐年收敛**的状态，但在用于正式政策模拟前，以下几处按简化持有、需先激活/细化：

- **生物燃料 / 糖 / OTO / DDG 产量按基期校准持有**（`PRD0`，未价格响应）；燃料需求 `FUE` 亦持有于基期。做生物燃料/糖政策前需接入其价格响应块。
- **目标价格楔子 TW 未启用**。TRQ 基期档位及 GAMS 对配额恰好绑定项设置的分数 `Z0` 已复现，但投影期 `Z0` 固定，尚不随进口量内生切换。
- **中国模块目前用 CASM 数据 + PEATSim 中国弹性**：即中国的*数据*来自 CASM，但中国的*行为方程*（面积/单产/需求响应）仍是 PEATSim 的中国弹性。若需中国行为**完全由 CASM 方程接管**（CASM 自己的供给/需求函数、政策闭合），应按牛肉模拟接口做 **CASM ↔ 世界价格迭代联立**：世界模型出清得世界价格 → 喂给 CASM 求中国均衡 → 中国净贸易回抛世界模型 → 迭代至一致。此架构已预留——**这正是后续 `casm_prov/prov_world.py`（省级 CASM ↔ 世界）实际实现的方案**。

---

## 8. 文件清单

| 文件 | 内容 |
|---|---|
| `README.md` | 模型概览、设计规则表、运行说明、验证摘要 |
| `run_baseline.py` | 顶层入口：跑 2024–2035 基准，输出 CSV + 基准检查 |
| `cw/__init__.py` | 包标记（空）|
| `cw/gdxxrw.py` | GAMS gdxxrw 风格的符号加载（`load_symbols`，从 Index 页驱动读多张表）|
| `cw/xls_reader.py` | 纯 Python BIFF8/.xls 读取器（无 xlrd 依赖）|
| `cw/data.py` | 数据层：13 区 RAWDATA 组装 · **CASM 中国覆盖 + ROW 反向吸收** · 账户闭合 · 世界贸易再平衡 |
| `cw/calib.py` | 校准层：价格块参数 · PEATSim 弹性（部分调整缩放）· 贸易分区 · 基期世界价格 |
| `cw/model.py` | 模型层：核心行为块 · NETERR 边界闭合 · 带回溯牛顿求解 · 基准检查 |
| `cw/simulate.py` | 动态层：2024–2035 递归（逐年宏观/关税/滞后 → 求解世界价格）|
| `docs/TECHNICAL_REPORT.zh.md` / `.en.md` | 本技术报告（中/英）|

**输出**（`output/`，运行时生成）：
- `casm_world_results_long.csv` —— 长表（商品 / 区域 / 年 / 变量 / 值）；
- `casm_world_benchmark.txt` —— 2023 基准复现检查。

**运行**：

```bash
python3 run_baseline.py     # 基准 2024–2035（约 1 分钟），输出 CSV + 基准检查
python3 -m cw.data          # 仅数据层：世界平衡与中国覆盖检查（打印中国基年 + 最大调整项）
```

依赖：`numpy`、`openpyxl`。无需 GAMS / xlrd（自带纯 Python 旧版 .xls 读取器）。输入路径可由 `CASM_DIR`、`SILK_DIR`、`PEATSIM_DIR`、`CASM_WORLD_XLSX` 覆盖。

**相关模块**：`base/`（CASM Python 中国单区基准）· `casm_prov/`（省级 CASM，其 `prov_world.py` 实现了本报告 §7 所述的省级 CASM ↔ 世界价格迭代联立）· 上游血缘：USDA ERS PEATSim → SILK → SILK Python 移植版 → 本模型。
