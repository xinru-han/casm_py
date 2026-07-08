# SILK-MGA 全球农业局部均衡模型 Python 版技术报告（silk）

**版本**：2026-07 · **代码**：`/root/data/CASM/casm_py/silk/` · **仓库**：`git@github.com:xinru-han/casm_py.git`

---

## 1. 背景与目标

SILK-MGA（SILK Model for Global Agriculture）是一套 GAMS 编写的全球农业局部均衡模型：24 个区域、31 种商品，以**净贸易**形式在世界市场上出清——每种商品一个世界价格，由"全球出口 = 全球进口"决定。本项目将其**独立地**转写为 Python，方法学沿用先前的 CASM Python 转写（数据层 / 校准层 / 模型层三段式，MCP 化简为最小未知量牛顿求解），并将基期由原 GAMS 的 2022 前推至 **2023**，投影区间 **2024–2035**。

**独立版定位**（经与用户确认）：SILK 作为**独立模型**运行，**不与 CASM 联立**。它自带完整的数据读取、校准、求解与递归投影管线，输入仅依赖 `numpy`，无需 xlrd / GAMS / LibreOffice。原始 GAMS 源码位于 `/root/data/CASM/SILK Model/baseline/2027/`。

> **说明**：SILK 是 CASM-World 里 PEATSim 世界模块所复用的**祖先结构**。CASM-World 的世界侧块沿用了这里的价格块公式、贸易分区与世界出清逻辑；因此本报告也可作为理解 CASM-World 世界侧的参考。二者在本仓库中并行存在（本 silk/ 为独立版，CASM-World 为联立版）。

---

## 2. 覆盖范围（24 区域 × 31 商品）

**24 区域**（含 ROW）：美国 / 欧盟 / 日本 / 加拿大 / 墨西哥 / 巴西 / 阿根廷 / 中国 / 印度 / 澳大利亚 / 新西兰 / 韩国 / 俄罗斯 / 巴基斯坦 / 乌克兰 / 泰国 / 埃及 / 印度尼西亚 / 伊朗 / 马来西亚 / 越南 / 土耳其 / 菲律宾 + **ROW（世界其他地区）**。

**31 商品**：谷物、油籽 / 植物油 / 油粕、糖、棉花、肉类、奶及乳制品、生物燃料。品种按行为块归组，主要子集包括：

| 子集 | 内容（示例）| 行为 |
|---|---|---|
| `crop` | 稻谷、小麦、玉米、其他粗粮、油籽、棉花、糖料 | 面积 × 单产（对数线性、部分调整）|
| `oilseed` → `oil/meal` | 大豆等油籽经**压榨**产出植物油与油粕 | 压榨量响应压榨毛利 MGN |
| `meat` | 各类肉；**奶（MLK）在 meat 集内** | 供给含**饲料成本项** feCost |
| `dairy` | 黄油、脱脂奶粉等乳制品 | 产量正比于奶产量 |
| `sugar/scsb` | 糖（SUG）及制糖投入作物 | 制糖投入为行为需求，糖产量暂固定于基年 |
| `fuel` | 乙醇 ETH、生物柴油 BDI、酒糟 DDG | 暂固定于基年（校准常数）|
| `itrd/intrd` | 可贸易 / 不可贸易商品 | 决定是否携带世界价格未知量 |

**非空间净贸易结构**：模型不追踪双边流向，只追踪每区每商品的净贸易 NET = 产量 + 期初库存 − 消费 − 期末库存，进出口毛额由贸易分区（见 §5）闭合，世界市场按每种可贸易商品出清。

---

## 3. 与 GAMS 源码对应

严格沿用 CASM 转写的三段式，逐文件对应原 GAMS：

| GAMS | Python | 内容 |
|---|---|---|
| `GDXXRW` + 旧版 `.xls` | `silk/gdxxrw.py` + `silk/xls_reader.py` | Excel / BIFF8 数据读取（纯 Python，无需 xlrd / GAMS）|
| `bench.gms`（数据部分）| `silk/data.py` | RAWDATA 组装、ROW 世界平衡、基期处理 |
| `bench.gms`（参数部分）| `silk/calib.py` | 价格块、弹性、贸易分区、校准截距 |
| `bench.gms`（模型部分）| `silk/model.py` | MCP 系统与世界价格求解器 |
| `future/futuresec.gms` | `silk/simulate.py` | 2024–2035 递归投影循环 |
| — | `silk/run_baseline.py` | 求解基准 + 输出 CSV + 基准检查（顶层驱动）|

**校准思路对应 GAMS**：`calib.py` 复算处理弹性（含 `(1−λ)` 部分调整缩放）、基期价格块（`PRF0/PRFC0/PIM0/PEX0/PDOM0/PCN0/PFE0/PPR0`）、贸易分区指示集，以及供给侧乘性截距；压榨 / 乳制品 / 需求 / 生物燃料 / 库存的截距在 `model.py` 的建模步（`_calibrate_intercepts`）中补齐，令"基期价格 + 上一年滞后 → 精确复现基年量"（对应 GAMS 的 `*BASEEQ` 校准恒等式，如 `ESTBASEEQ`）。

**部分调整速度**（`calib.py`，对应 GAMS λ）：作物 / 压榨 / 乳制品 `LAM_CROP=0.10`，肉与奶供给 `LAM_MEAT=0.25`，单产 `LAM_YLD=0.10`，奶需求 `LAM_MLKP=0.20`，库存价格弹性 `ESTELA=−0.10`。

---

## 4. 纯 Python 旧版 `.xls` 读取器（关键工程点）

SILK 的**弹性 / 价格 / 政策**数据只以旧版 `.xls`（OLE2 / BIFF8 二进制格式）分发，而本环境既无 `xlrd`，也无 LibreOffice / GAMS 可供转换。为此本项目自带 `xls_reader.py`——一个纯 Python 的旧版 `.xls` 读取器：

- **OLE2 复合文档容器解析**：读取头部、FAT / mini-FAT / DIFAT 扇区链、目录项，抽取命名流（`Workbook` / `Book`），大流走 FAT、小流走 mini-FAT。
- **BIFF8 记录流解析**：识别 `BOF/EOF`（子流边界）、`BOUNDSHEET`（工作表目录）、单元格记录 `NUMBER / RK / MULRK / LABEL / LABELSST / FORMULA`（含数值结果与缓存字符串结果的 `STRING` 后继记录）。
- **共享字符串表（SST）+ `CONTINUE` 跨记录拼接**：SST 可跨多条 `CONTINUE` 记录溢出，且单个字符串的字符载荷可能在段边界处断裂、下一段以新的 1 字节宽窄标志重新声明；`_SegReader` / `_parse_sst` 精确处理这些边界。
- **RK 值解码**：处理整数 / 浮点两种编码及 `×1/100` 缩放位。

接口设计上，`_BiffSheet` 暴露与 openpyxl 版 `Sheet` 一致的 `get(row, col)`（1 索引）/ `cells / max_row / max_col`，因此**同一套 `load_symbols` 机制对 `.xls` 与 `.xlsx` 一视同仁**——`gdxxrw.py` 按扩展名自动选择读取后端。

**成效**：全部数据文件均成功加载——`0model`、`elasticityPolicyPrice.xls`、`bioElasticities`、`fueConv`、`sugConv`、`Macrodata`、`TariffCuts`、`transfact.xls`、`magic*.xls`、`USApolicies.xls`。这是脱离 GAMS 生态、把 SILK 端到端跑在纯 Python 上的关键前提。

---

## 5. 求解方法（世界价格系统）

**化简为世界价格系统**（与 CASM 转写同构）：全局唯一耦合的未知量是各**可贸易商品的世界价格** `PRF(i)`（约 26 个），而非各区各变量的大 MCP。

给定 `PRF`，一切随之**前向闭式算出**：

1. **价格块**（`_prices`，贸易份额 θ 固定于基期）：
   - 本币世界价 `PRFC = PRF · rxch`；
   - 进口平价 `PIM = (1 + Tm + Z0·Tm2)·PRFC + TRANS`（含关税、TRQ 配额外档 Z0、运输因子）；
   - 出口价 `PEX = PRFC`；
   - 国内价 `PDOM = θ·PEX + (1−θ)·PIM`（不可贸易商品 `PDOM = PRFC`）；
   - 消费价 `PCN = (1 + Tc)·PDOM`、饲料价 `PFE = PCN + FEEDPRFAC·(PRFC − PCN)`、生产者价 `PPR = PDOM + TW0`。
2. **供需量**（`_quantities`）：作物面积 × 单产、肉 / 奶供给（含饲料成本）、油籽压榨 → 油 / 粕、乳制品、食用需求（含 GDP 弹性）、饲料需求、其他用途、库存与消费，进而得净贸易 `NET`。
3. **贸易毛额闭合**（`_trade`）：按四类分区把净贸易拆成进出口——`exp2`（进口行为、出口残差）、`expz`（净进口才进口）、`imp2`（出口行为、进口残差）、`impz`（净出口才出口）。
4. **世界出清**：对每种可贸易 i，`Σ_r EXP(i,r) − Σ_r IMP(i,r) = 0`，与 `PRF(i)` 互补。

用**牛顿法**在 `PRF` 上求解这一方阵系统（`solve_world`）：数值雅可比（前向差分）+ 线性解 / 最小二乘回退 + 步长阻尼（相对步幅超 0.5 时缩放）+ 价格下限。各区通过 `(nI, nR)` 向量化数组**并行计算**。半光滑（Fischer–Burmeister）仅在毛流非负下界绑定处才需要，基期附近下界松弛。`set_year()` 按年切换宏观（POP / RGDP / 汇率）与关税，截距保持基期校准不变，从而支撑逐年递归。

**关键模型特性 / 处理约定**：
- **单位 ÷1000**：世界价格与配额均按 GAMS 口径除以 1000；
- **截距内嵌 2022→2023 趋势**：滞后项用 base(2023)/prev(2022) 比值，把这一年增长作为**永续基线趋势**（复刻 GAMS 行为）；
- **奶（MLK）∈ meat 集**，奶价硬编码为 `0.9·(butter/21.80 + ndm/10.59)`，并派生 `FMK = MLK/0.9`、`ODA = MLK·5/0.9`；
- **feCost 用基年饲料量**：肉供给的饲料成本项以基期 `FEES0` 权重乘当期饲料价；
- **ROW 为普通区域**：世界再平衡后 ROW 与其他 23 区一视同仁参与求解；
- **NETERR 贸易边界修正省略**：基期附近无影响；仅当某区毛贸易触零时才需要（见 §7）。

---

## 6. 验证

**2023 基准复现**：`forward(PRF0)` 在基期价格 + 上一年滞后下，**产量 / 消费 / 面积 / 进口 / 出口 / 世界出清全部精确到机器精度（~1e-13）**，达到 GAMS 基准复现标准（`objval ≤ 1e-7`）。`benchmark()` 逐符号报告最大绝对偏差。

**求解器稳健性**：从 **±20% 扰动**的世界价格出发，牛顿法 **7 步收敛**（残差 8.5e-14），精确恢复基准——证明世界价格系统良态、雅可比可靠。

**递归投影 2024–2035**：全部年份收敛（世界出清 ~1e-10，每年 3–4 次迭代）。中国轨迹经济合理：

- **大豆进口依赖加深**（约 112 → 125 Mt）；
- **谷物近自给**；
- **肉类进口增长**。

**规模**：`gdxxrw / xls_reader / data / calib / model / simulate` 合计约 **1800 行**（实测 1794 行）。

---

## 7. 待细化（为更丰富的投影）

以下模块在基准复现下已足够精确，但为面向政策的更丰富投影可进一步行为化：

- **生物燃料（ETH / BDI / DDG）与糖（SUG）产量、以及 OTO（副产油）暂固定于基年**（校准常数，尚未价格响应）。核心的谷物 / 油籽 / 油粕 / 肉 / 乳 / 压榨块已**完全行为化**。
- **饲料需求仅用自价格 `fedela`**（自价格近似），尚未接入完整交叉价格矩阵。
- **目标价格楔子 `TW0 = 0`**：基准 benchmark 不含目标价格支持楔子；接入后 `PPR = PDOM + TW0` 即可承载生产者支持政策。
- **NETERR 贸易边界修正省略**：基期附近无影响；当某区某商品毛贸易被推至零 / 触界时需补上非负下界的半光滑处理，否则残差闭合可能出现微小负值被截断。

---

## 8. 文件清单

| 文件 | 内容 |
|---|---|
| `silk/xls_reader.py` | 纯 Python 旧版 `.xls`（OLE2 + BIFF8）读取器：复合文档容器、记录流、SST/CONTINUE、RK 解码 |
| `silk/gdxxrw.py` | GDXXRW 式符号加载：按扩展名统一 `.xls`/`.xlsx`，`load_symbols` 抽取参数表 |
| `silk/data.py` | 数据层：RAWDATA 组装、ROW 世界平衡、基期（2023）/ 前期（2022）处理、集合与索引 |
| `silk/calib.py` | 校准层：处理弹性（含 1−λ 缩放）、基期价格块、贸易分区、供给侧截距 |
| `silk/model.py` | 模型层：价格块、全供需量、贸易闭合、截距补校准、世界价格牛顿求解、`benchmark()` |
| `silk/simulate.py` | 投影层：2024–2035 递归（逐年 `set_year` + 滞后更新 + `solve_world`）+ 中国轨迹摘要 |
| `silk/run_baseline.py` | 顶层驱动：求解基准、输出长表 CSV 与基准复现检查 |
| `silk/__init__.py` | 包标记 |
| `README.md` | 使用说明与快速上手 |
| `docs/TECHNICAL_REPORT.zh.md` / `.en.md` | 本技术报告（中 / 英）|

**运行**：

```bash
python3 run_baseline.py        # 求解基准 2024–2035，输出 CSV + 基准检查
python3 -m silk.model          # 仅验证 2023 基准复现
python3 -m silk.simulate       # 递归投影 + 中国轨迹摘要
```

依赖仅 `numpy`。SILK 数据目录默认 `/root/data/CASM/SILK Model/baseline/2027`，可用 `SILK_DIR` 覆盖。

**相关模块**：`base/`（CASM Python 基准，转写方法学来源）· CASM-World（复用 SILK 结构的中国 + 世界联立版；本 silk/ 为独立版）
