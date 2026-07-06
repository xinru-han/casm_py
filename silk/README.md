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
