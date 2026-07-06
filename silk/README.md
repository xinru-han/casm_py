# SILK-MGA Python — 全球农业局部均衡模型 Python 版

GAMS 版 SILK Model for Global Agriculture (SILK-MGA) 的 Python 转写。
参考 CASM 模型的转写方法,独立实现,基期 2023,投影 2024–2035。

## 覆盖范围
- **24 区域**:美/欧盟/日/加/墨/巴西/阿根廷/中国/印度/澳/新/韩/俄/巴基斯坦/乌克兰/泰/埃及/印尼/伊朗/马来/越/土/菲 + ROW(世界其他)
- **31 商品**:谷物、油籽/油/粕、糖、棉、肉、奶及乳制品、生物燃料
- 非空间净贸易模型:每种商品一个世界价格,由全球出口=进口出清

## 模块(对应 GAMS)
| GAMS | Python | 内容 |
|---|---|---|
| GDXXRW + 旧版 .xls | `silk/gdxxrw.py` + `silk/xls_reader.py` | Excel/BIFF8 数据读取(纯 Python,无需 xlrd/GAMS) |
| bench.gms(数据部分) | `silk/data.py` | RAWDATA 组装、ROW 世界平衡、基期处理 |
| bench.gms(参数部分) | `silk/calib.py` | 价格块、弹性、贸易分区、校准截距 |
| bench.gms(模型) | `silk/model.py` | MCP 系统与求解器 (进行中) |
| future/futuresec.gms | `silk/simulate.py` | 2024–2035 递归循环 (进行中) |

## 数据读取器亮点
SILK 的弹性/价格/政策数据只有旧版 `.xls`(OLE2/BIFF8)格式,本项目自带纯
Python 的 `xls_reader.py`(OLE2 复合文档 + BIFF8 记录解析),无需 xlrd 或
LibreOffice 即可读取。所有数据文件(.xls + .xlsx)统一通过 `load_symbols` 加载。

## 运行

```bash
python3 run_baseline.py          # 求解基准 2024–2035,输出 CSV + 基准检查
python3 -m silk.model            # 仅验证 2023 基准复现
python3 -m silk.simulate         # 递归投影 + 中国轨迹摘要
```
依赖:`numpy`(纯 Python,无需 xlrd/GAMS/LibreOffice)。
SILK 数据目录默认 `/root/data/CASM/SILK Model/baseline/2027`,可用 `SILK_DIR` 覆盖。

输出(`output/`):
- `silk_results_long.csv` — 长表(商品/区域/年/变量/值)
- `silk_benchmark.txt` — 2023 基准复现检查

## 验证

- **2023 基准复现**:产量/消费/面积/进出口/世界出清全部精确到机器精度(~1e-13),
  达到 GAMS 基准复现标准(objval≤1e-7)。
- **求解器**:从 ±20% 扰动的世界价格出发,牛顿法 7 步收敛(残差 8.5e-14),精确恢复基准。
- **递归投影**:2024–2035 全部收敛(世界出清 ~1e-10,每年 3–4 次迭代)。
- 中国轨迹经济合理:大豆进口依赖加深、谷物近自给、肉类进口增长。

## 求解方法

化简为**世界价格系统**:全局未知量只有各贸易商品的世界价格 PRF(i)(~26 个)。
给定 PRF,每个区域的价格块(PRFC/PIM/PEX/PDOM/PCN/PFE/PPR)是公式(贸易份额 θ
固定于基期),所有供需量与净贸易随之前向算出;世界市场出清(全球出口=进口 ⊥ PRF)
用牛顿法求解。区域用向量化数组并行计算。
