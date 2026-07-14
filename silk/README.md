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
| bench.gms(模型) | `silk/model.py` | 化简世界价格系统与求解器 |
| future/futuresec.gms | `silk/simulate.py` | 2024–2035 递归循环 |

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
依赖:`numpy`、`openpyxl`(无需 xlrd/GAMS/LibreOffice)。
SILK 数据目录默认 `/root/data/CASM/SILK Model/baseline/2027`,可用 `SILK_DIR` 覆盖。

输出(`output/`):
- `silk_results_long.csv` — 长表(商品/区域/年/变量/值)
- `silk_benchmark.txt` — 2023 基准复现检查

## 验证

- **2023 基准复现**:各数量最大偏差 ≤1.14e-13,贸易恒等式偏差
  ≤6.22e-15。
- **递归投影**:2024–2035 全部收敛,最大世界出清残差 6.87e-9,
  每年 4–5 次迭代;逐年 `EXP-IMP=NET` 最大偏差 7.11e-15。
- 中国 2023→2035 机械基线:大豆净进口 111.93→115.62 Mt,
  玉米净进口 27.12→17.81 Mt,猪肉净进口 1.84→11.02 Mt。

## 求解方法

化简为**世界价格系统**:全局未知量只有各贸易商品的世界价格 PRF(i)(~26 个)。
给定 PRF,每个区域的价格块(PRFC/PIM/PEX/PDOM/PCN/PFE/PPR)是公式(贸易份额 θ
固定于基期),所有供需量与净贸易随之前向算出;世界市场出清(全球出口=进口 ⊥ PRF)
毛贸易边界按 GAMS `NETERR` 互补条件的闭式 `max` 规则切换,确保
`EXP-IMP=NET`;世界价格用有限性检查、相对步长限制和回溯牛顿法求解,
不收敛时抛出异常而不是继续递推。区域用向量化数组计算。

## 已知限制

生物燃料/糖/DDG/OTO 产量及燃料需求仍固定在基期;目标价格楔子未启用;
TRQ 基期档位已复现但投影期不内生切档。因此结果是校准模型的机械基线,
不应直接解释为政策预测。
