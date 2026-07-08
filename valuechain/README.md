# 产业价值链 — 中国农业全产业链核算模块

基年2023，底座复用 `/root/data/CASM/io_impact`（211部门IO → 国产品化 → CASM品种级B层221部门 + SAM/城乡两户/就业卫星）。

## 文件

| 文件 | 内容 |
|---|---|
| `valuechain.py` | 核心库：环节分组(11环节)、food dollar、分品种画像、消费端农户份额、组间对比 |
| `run_valuechain.py` | 主流程：`python3 run_valuechain.py` → output/*.csv + 终端AFS摘要 |
| `technical_report_zh.md` / `technical_report_en.md` | **完整技术报告（中/英）**：定位、数据、五层构建理论、指标层公式、结果、校验、局限、复现 |
| `构建方法与数据.md` | 完整技术文档（方法卷）：五层构建流程、全部数据源、公式、参数表、校验体系、局限、复现指南 |
| `价值链核算报告.md` | 结果报告（方法、四张主表、发现、局限、扩展接口） |
| `研究说明.md` | 方法卷+结果卷合订研究说明（v1.2） |
| `output/food_dollar.csv` | FAH/FAFH/合计 × 宽窄口径 × 11环节份额 |
| `output/commodity_chains.csv` | 17个农业部门：乘数/富民系数/就业/前后向关联/APL/去向结构 |
| `output/farm_share_by_product.csv` | 30个食物最终产品的农户份额（生产者/消费者价格双口径） |
| `output/group_compare.csv` | 大宗粮食/特色种植/油料大豆/畜禽/水产 记分板 |
| `macrodata.py` | 其他宏观数据读取器（住户年鉴加密xls解密、集贸价格），供三项v1.1升级 |
| `output/farm_share_by_product_v2.csv` | 购买口径农户份额（分品类加价率：集贸价÷CASM农场价） |
| `output/reconciliation.csv` | 宏微观对账（IO食物篮子 vs 住户调查食品烟酒 = 1.234） |
| `output/farm_share_by_product_v3.csv` | **主口径**农户份额（SUT官方分组加价结构×κ=1.79） |
| `output/quintile_fumin.csv` | SAM4五等份富民系数（155账户，土地要素+城乡×五等份住户） |

## 核心读数速览

- 在家食物每1元：农业45.2分、加工11.5分、流通15分、进口漏出8分
- 在外餐饮每1元：农业21.3分、餐饮36.7分 → 外食率上升将结构性压低农户份额
- 农户份额递减曲线(v3官方结构)：鲜活0.60–0.69 → 初加工0.32–0.41 → 深加工0.09–0.19 → 植物油0.016
- 五等份富民(SAM4)：种植每1元产出需求给农村0.31–0.43元(大豆最高) vs 畜牧渔0.20元
- 特色种植3.4万亿产出、加工去向仅14%（大宗粮食52%）——链条化是短板也是空间

## 依赖

`io_impact` 的 `casm_runs.pkl`（CASM基线输出，用作B层拆分权重）与
`/root/data/数据/2023投入产出表/b01.xls`。糖料权重用SUGA别名修补（见 `load_layer`）。
