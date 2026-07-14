# CASM Python - 中国农业产业模型 Python 版

GAMS CASM（中国农业产业模型 v2.2.8）的 Python 复现及区域、土地、空间、
世界市场和价值链扩展。核心 CASM 直接读取原模型 Excel 输入，用
Fischer-Burmeister 半光滑牛顿法替代 PATH；无需 GAMS 许可证即可运行。

## 模型目录

| 目录 | 模型与用途 | 主要入口 |
|---|---|---|
| `base/` | 全国 CASM 基准模型，2025 基年、2026-2035 递归 | `run_base.py`, `compare.py` |
| `base_land/` | CASM + 总播种面积上限/稀缺租金闭合 | `run_land.py`, `compare.py` |
| `grid/` | CASM + 四种作物 5 角分网格配置 | `run_grid.py`, `compare.py` |
| `casm_world/` | CASM 数据嵌入 PEATSim/SILK 世界市场 | `run_baseline.py` |
| `casm_prov/` | 31 省区域均衡及省-全国-世界联立 | `run_prov.py`, `run_prov_world.py` |
| `valuechain/` | IO/SAM 农业价值链、food dollar 与富民系数 | `run_valuechain.py` |
| `silk/` | 独立 SILK-MGA 世界农业模型 Python 版 | `run_baseline.py` |
| `beef/` | 牛肉贸易政策专项情景 | `beef_run.py` |

各目录的 README 和中英文技术报告说明模型方程、数据口径、闭合与限制。

## 环境

建议使用 Python 3.10 或更高版本。核心依赖包括 `numpy`、`pandas`、
`scipy`、`openpyxl`；网格数据构建另需 `rasterio`，价值链住户年鉴读取另需
`msoffcrypto-tool`。SILK/CASM-World 自带旧 `.xls` 的纯 Python 读取器。

外部输入路径可通过环境变量配置：

| 环境变量 | 内容 |
|---|---|
| `CASM_DIR` | CASM 的 `0data.xlsx`、`1parameter.xlsx`、`2simulation.xlsm` 目录 |
| `SILK_DIR` | SILK/PEATSim 基准输入目录 |
| `PEATSIM_DIR` | PEATSim 参数目录 |
| `CASM_WORLD_XLSX` | 世界模型主数据工作簿 |
| `CASM_PROV_DATA_DIR` | 31 省平衡表目录 |
| `CASM_IO_IMPACT_DIR` | 价值链依赖的 `io_impact` 根目录 |
| `CASM_RUNS_PKL` | 价值链使用的可信 CASM 运行归档 |
| `CASM_MACRO_DATA_DIR` | 价值链住户和农产品价格年鉴的数据根目录 |

未设置时，程序使用本机 `/root/data/CASM` 数据布局的兼容默认值；代码模块始终
优先使用本仓库版本，不再隐式导入其他 CASM Python 副本。

## 快速验证

```bash
# 全国模型：逐表对照已有 GAMS/PATH 参考结果
cd base && python3 compare.py
cd ../base_land && python3 compare.py
cd ../grid && python3 compare.py

# 世界模型完整递归
cd ../casm_world && python3 run_baseline.py
cd ../silk && python3 run_baseline.py

# 省级模型（从仓库根目录运行）
cd ..
python3 -m casm_prov.run_prov
python3 -m casm_prov.run_prov_world

# 价值链；默认任一必需组件失败即非零退出
cd valuechain && python3 run_valuechain.py
```

`valuechain/run_valuechain.py --allow-partial` 只适用于明确接受缺失可选输出的探索性
运行。标准验证不得使用该参数。

## 模拟接口

全国 CASM 的增长率覆盖接口供土地、网格和政策情景共同使用：

```python
from casm.simulate import run_base

overrides = {
    "AYGR0": {("RICE", str(year)): 2.0 for year in range(2026, 2036)}
}
d, calibration, model, results = run_base(
    "/root/data/CASM/CASM20260514",
    growth_overrides=overrides,
)
```

覆盖值以百分比表示，必须有限且大于 `-100`；商品、年份和维度不合法会直接报错。
`MMGR0` 虽由原 GAMS 输入加载，但原动态方程未使用，因此不接受覆盖。

## 基准验证

全国基准已有 GAMS/PATH 结果作为回归基线：53 张结果表、8798 个单元格全部通过，
最大绝对偏差约 `1.7e-7`。世界模型另检查基年复现、分区域物料平衡、毛贸易与净贸易
恒等式及逐年世界市场出清；省级和空间模型检查全国控制总量与面积/调运守恒。

本轮七模型代码审查、必改项和后续建议见
[`docs/CODE_REVIEW_2026-07-14.md`](docs/CODE_REVIEW_2026-07-14.md)。

## 作者与联系

韩昕儒（Han Xinru），中国农业科学院农业经济与发展研究所（IAED/CAAS）
Email: hanxinru888@gmail.com

## 许可

代码基于 GAMS CASM 源码及项目定制需求。
