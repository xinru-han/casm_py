# China Agri-Food Whole-Value-Chain Accounting Module — Technical Report (valuechain)

**Version**: 2026-07 (v1.2) · **Code**: `/root/data/CASM/casm_py/valuechain/` · **Repo**: `git@github.com:xinru-han/casm_py.git` (main)

---

## 1. Background and Goal

CASM and its satellite modules pin down output, trade and prices of the national/provincial agricultural system, but offer no measure of the **vertical value chain** — "as a farm product travels from field to table, how is each 1 yuan split across stages." The policy agenda of "whole-value-chain development," "linking farmers to the chain," and "farmer-enrichment industries" all point at one set of questions:

> **For every 1 yuan a resident spends on food, how many cents does the farmer capture? How much goes to processing, distribution, catering? How do different commodities (bulk grain vs feature-cropping vs livestock/aquaculture) differ in chain length, value-added destination, and their power to pull rural income and employment? Who actually shares the income the industry generates?**

This module (valuechain) takes 2023 as the base year and, on a CASM-commodity-caliber input-output foundation, builds a **China agri-food whole-value-chain accounting system**, producing three core measures: a China **food dollar** (food-dollar decomposition), **per-commodity value-chain portraits**, and **at-consumption farm share**, plus a **quintile farmer-enrichment (fumin) coefficient** and a **macro-micro reconciliation**. It is **accounting, not general equilibrium** — every "pull/induce" is in a Leontief/SAM-multiplier sense; counterfactuals go through CASM + `bridge.py`.

---

## 2. Foundation: io_impact's B-Layer 221 Sectors

This module does not rebuild the IO/SAM; it **reuses the results of `/root/data/CASM/io_impact`** as its foundation, which provides a CASM-commodity-caliber IO table plus satellite accounts. The chain is built bottom-up:

```
Data layer   2023 national IO table (211-sector competitive b01 + 42-sector non-competitive b04 calibration)
             CASM baseline commodity balance sheet (25 commodities: output/use/trade/price)
             cost-return panel (commodity input intensity) · Statistical Yearbook 2024 · flow-of-funds · SUT
                ↓
A layer      Domesticization: competitive → approx. non-competitive (imports removed by commodity end-use)   211 sectors
                ↓
B layer      Commodity split: grain→rice/wheat/maize/other; other-ag→soy/oil/cotton/sugar/tuber/veg/fruit/residual   221 sectors
                ↓
Satellite    Employment satellite · urban-rural labour-compensation split · urban-rural two-household Type II · SAM (incl. SAM v4 quintiles)
                ↓
Measure      food dollar · per-commodity portraits · at-consumption farm share · quintile fumin · group scoreboard   (this module valuechain.py)
```

Data through satellite layers are built by io_impact modules and **reused unchanged**; the measure layer is new. **io_impact SAM v4 is complete and connected**: official margins/product taxes (the v3 main markup caliber) and quintile households (quintile fumin) are both in use.

**Engineering notes** (the key pitfalls in connecting the foundation):

- **SUGA→SUGC alias patch**: the split spec expects sugar-crop codes SUGC/SUGB, but the CASM table only has SUGA (sugar); `valuechain.load_layer` sets `SUGC=SUGA` as an alias, using the sugar value as an approximate split weight for the sugar crop (weights only; no change to shared code). `split_sam4` also needs the SUGA alias.
- **SAM4 fumin injects the activity account**: `impact_sam4.build` uses relative paths, so the pkl absolute path must be passed; the quintile fumin coefficient is **injected into the a-activity account** (1 yuan of domestic production demand). Injecting the c-commodity account counts import leakage and distorts the result (soybean's commodity-caliber rural income is only 0.06 yuan/yuan — exactly the import-dominated signature).

---

## 3. Five-Layer Build Pipeline

### Layer 1: IO table read and notation (data layer)

Read from b01 and used throughout (unit: 10k yuan): intermediate flows $Z$ (211×211), final-use columns $F$, gross output $GO$, imports $IM$, four value-added rows $VA$; input-output coefficients $A = Z\,\widehat{GO}^{-1}$ (columns divided by output). Identity checks (tol 1e-15):

$$
\text{row: }\ GO_i = \textstyle\sum_j Z_{ij} + \sum_k F_{ik} - IM_i, \qquad
\text{column: }\ GO_j = \textstyle\sum_i Z_{ij} + TVA_j
$$

The producer-price competitive table is used because 2023 publishes only these two calibers: the competitive table mixes imports into the use side (needs domesticization, Layer 2), and producer pricing means distribution markups are booked separately in the wholesale/retail/transport rows (needs margin allocation, Layer 5) — these are the two key caliber treatments of this accounting.

### Layer 2: Domesticization (competitive → approx. non-competitive, A layer)

The competitive table's $Z$, $F$ contain imports, so a direct inverse overstates domestic ripple. Two levels:

**(a) Proportional (default, by row)**: import share of row $i$ (exports assumed fully domestic)

$$
\mu_i = \frac{IM_i}{\sum_j Z_{ij} + \sum_k F_{ik} - EX_i}, \quad \mu_i\in[0,1], \qquad Z^d = (1-\mu)\odot Z
$$

**(b) Commodity-targeted (ag rows, overrides proportional)**: imports concentrated on a specific end-use (typically imported soybean → crushing) cannot be spread proportionally. Each CASM commodity $c$'s import value $QM_c\times P_c$ is split by its own end-use structure — crushing/processing share → the matching processing-sector column (soy/oilseed → vegetable-oil processing, sugar crop → sugar products, veg/fruit → veg/fruit processing, rice/wheat → grain milling), feed share → feed-processing column, food share → urban/rural consumption column. Targeted values are capped at each cell's total use; the remainder is spread proportionally.

The direct consequence is central to interpretation: **the "soybean" row in the domesticized table barely flows to vegetable-oil processing** (imported beans fill crushing use), and domestic beans take a "food-bean" position — not a data error, but the in-table image of a "domestic-for-food, imported-for-crushing" dual-track structure. Check: aggregating the domesticized 211 table to 42 sectors versus the official non-competitive b04, the **domestic-multiplier deviation is within ±4%**.

### Layer 3: B-layer commodity split (211 → 221 sectors)

Split "grain" into rice/wheat/maize/other-grain (4 sub-sectors) and "other agricultural products" into soy/oilseed/cotton/sugar/tuber/veg/fruit/residual (8 sub-sectors).

- **Output-value share**: sub-sector share = CASM commodity output value $\sum_{c\in s}QX_cP_c$ over the parent; the **residual sub-sector** (other cropping: tea, tobacco, medicinal herbs, natural rubber and other CASM-uncovered items) = parent output − sum of named commodity output.
- **Column split + cost-structure re-arrangement**: default sub-column = parent column × output share (inheriting parent tech); the five rows with the largest input differences (fertilizer, pesticide, refined petroleum, machinery, agricultural services) are re-arranged by the commodity input intensity of the cost-return panel:
  $$Z_{r,s} = Z_{r,parent}\times\frac{inten_{r,s}\cdot share_s}{\sum_{s'}inten_{r,s'}\cdot share_{s'}}$$
  the re-arrangement difference is absorbed by operating surplus (VA004) to restore column balance (parent total unchanged).
- **Row split (targeted + RAS)**: the parent row's destination follows CASM end-use, not output share (feed column by QDL, processing columns by QDP+QDC, consumption column by QDF, exports by QE); initial $B$ = convex combination of targeted weights and output shares ($\lambda=0.85$, positivity), then **RAS bi-proportional balancing** (row target = output share × parent row total, column target = original parent-row value) to 1e-10.
- **Import split**: by $QM_c\times P_c$ share (soybean imports far exceed its output share, so must be split by import value).
- **Checks**: B-layer aggregates back to A-layer at tol 1e-17; row/column balance 5e-11.

### Layer 4: Satellite accounts and urban-rural two-household model (satellite layer)

- **Employment coefficients** (census 96 major-class caliber): 2020 census by-industry major class (GB two-digit, 92 with values) employment structure × 2023 official three-sector employment totals, split within class by labour compensation, $e_i = $ employment$_i$/output$_i$ (10k persons/10k yuan). Classes already differentiate (cropping 01≈0.20, livestock 03≈0.09, fishery 04≈0.05 persons/10k yuan); commodities within a class stay homogeneous — interpret only down to the class.
- **Urban-rural labour-compensation split** (census structure + income-side λ calibration): the rural share of sector $i$ (class $c$) labour compensation is
  $$sh_i = \frac{r_c\lambda}{1-r_c+r_c\lambda}$$
  $r_c$ = the class's rural employment share (census), $\lambda$ = relative wage coefficient of rural resident workers (bisection so total rural labour compensation hits the income-side anchor: rural population × per-capita disposable × wage-income share). 2026-07 snapshot: $\lambda=0.251$, aggregate non-farm rural share $\rho=16.9\%$. Agricultural sectors use $r_c\approx0.81$ directly (**about one-fifth of agricultural labour compensation accrues to urban resident workers**, which lowers agricultural commodities' fumin from ~1.07 under the old caliber to 0.83–0.85).
- **Urban-rural two-household Type II augmented model** (source of the fumin coefficient): augment $A^d$ with two rows/columns (urban, rural households), $L_2 = (I-A_2)^{-1}$; the **fumin coefficient** = the rural-household row of $L_2$ over the first $n$ columns — the rural income sector $j$ induces per 1 yuan of final demand through the full "production → labour compensation → household consumption → re-production" loop.

### Layer 5: Measure layer (this module valuechain.py)

The 221 sectors map to **11 stages** (`stage_of`, by GB-code prefix + name keyword): agriculture (01–05), farm inputs, food processing (13017–15031, tobacco excluded), packaging, transport-storage, wholesale (51), retail (52), catering, energy, finance-insurance, other. On top of this the three core measures are computed (§4).

---

## 4. Core Measures

### 4.1 food dollar (decomposition of every 1 yuan of resident food spending)

**Food-final-product caliber**: agricultural food sectors (01–04, excluding cotton, forest products, agri-forestry-livestock-fishery services) + food-processing sectors (13017–15031). The wide caliber includes liquor/beverage/refined tea; the narrow one excludes them; neither includes tobacco.

**Basket construction** (domestic producer prices):

- **FAH (at-home)**: the food-commodity part of the urban/rural consumption columns (FU101+FU102), **plus the allocated distribution markup**. In the producer-price table, the wholesale/retail/freight/storage markup residents pay is booked separately; the food part is counted into the basket at
  $$\text{allocation share} = \frac{\text{resident food-commodity consumption}}{\text{resident goods consumption (GB code}\le43)} = 50.9\%$$
  (same as the USDA marketing-bill margin allocation).
- **FAFH (away-from-home)**: the full resident consumption column on catering sectors.

**Decomposition**: for basket vector $f$, induced value-added per sector $w = \hat v\,(I-A^d)^{-1}f$, $\hat v=\widehat{TVA/GO}$; stage share = $\sum_{i\in\text{stage}}w_i/\sum_i f_i$; **import-and-tax leakage** = $1-\sum_i w_i/\sum_i f_i$.

### 4.2 Per-commodity value-chain portraits (17 agricultural sectors)

For each agricultural sector: output multiplier $\sum_j L_{ji}$, value-added multiplier $(v'L)_i$, **fumin coefficient** (rural-household row of $L_2$, column $i$), employment coefficient $(e'L)_i$, backward linkage (column sum/mean), forward linkage (Ghosh inverse $G=(I-B)^{-1}$), **forward chain length APL** $\frac{\sum_j[G(G-I)]_{ij}}{\sum_j(G-I)_{ij}}$ (average propagation steps for output to reach final use), and destination structure (processing/feed/direct consumption/export/other).

### 4.3 At-consumption farm share (30 food final products, three calibers)

The domestic agricultural value-added embodied in 1 yuan of final demand for product $j$ is $FS_j^{prod} = \sum_{i\in\text{ag}}(\hat vL)_{ij}$, converted to consumer price $FS_j^{cons} = FS_j^{prod}/(1+m)$. The markup $m$ coexists in three calibers, each answering a different question:

- **v3 official structure (v1.2 main caliber)**: SUT food-group official margin shares → basic-price markup $m^{rel}_g = r^{mg}_g/(1-r^{mg}_g-r^{tp}_g)$ (cropping 7.9% / livestock 4.6% / fishery 8.6% / primary-processing 13.8% / food-manufacturing 17.7% / liquor-beverage-tea 31.2%), times $\kappa=1.787$ to calibrate to the resident food-retail markup pool (resident retail markup is ~1.8× the all-use average — a sensible direction).
- **v1 pool mean (legacy)**: overall food distribution markup $\bar m = 21.2\%$, consistent with the IO total.
- **v2 farm-market price pairs (market-purchase reference)**: farm-market price ÷ CASM farm price → purchase-caliber markups (vegetables 165%, fruit 393%, soybean 65%). The huge gap versus the IO mean stems from the IO including self-provisioning (zero markup) and short chains; implied self-provision dilution $\beta=0.334$.

### 4.4 Quintile fumin coefficient (SAM4)

On the commodity-split SAM4, take the multiplier $M=(I-\hat S)^{-1}$ (endogenous: activities + commodities + trc + factors + 10 households + enterprise), **injected into the a-activity account**, yielding the urban-rural × quintile household income induced per 1 yuan of commodity output demand. Difference from the two-household Type II fumin: SAM4 includes the land factor, three tiers of educated labour, flow-of-funds institutional transfers and the trc account — broader but not directly comparable in level.

---

## 5. Key Results

### 5.1 food dollar: China's at-home food-dollar farm share is 45.2 cents

| Stage | At-home FAH | Away FAFH | Total |
|---|---:|---:|---:|
| **Agriculture** | **0.452** | 0.213 | 0.393 |
| Farm inputs | 0.024 | 0.011 | 0.021 |
| Food processing | 0.115 | 0.078 | 0.106 |
| Transport-storage | 0.035 | 0.025 | 0.033 |
| Wholesale | 0.049 | 0.026 | 0.043 |
| Retail | 0.089 | 0.035 | 0.076 |
| **Catering** | 0.003 | **0.367** | 0.093 |
| Import & tax leakage | 0.081 | 0.101 | 0.086 |

2023 resident food consumption (IO caliber, includes liquor/beverage/tea, excludes tobacco) totals **13.9 trillion yuan** (FAH 10.5 + FAFH 3.4). China's at-home food-dollar farm share is **45.2 cents**, far above the US farm share (~14 cents) — high fresh/live consumption, short processing-and-marketing chains, and a low away-from-home rate are the three structural reasons. Away-from-home, agriculture takes only **21.3 cents** per yuan while catering takes 36.7 — as the away-from-home rate rises (FAFH is 24.6% now, ~55% in the US), the **overall farm share will structurally decline**. Distribution (transport + wholesale + retail) totals ~15 cents.

### 5.2 Per-commodity portraits (17 sectors) and three structural findings

| Commodity | Output (0.1bn yuan) | To processing | Direct consumption | APL | Fumin |
|---|---:|---:|---:|---:|---:|
| Rice | 6,012 | 0.614 | 0.114 | 2.11 | 0.852 |
| Maize | 8,543 | 0.401 (mostly feed) | 0.024 | 2.15 | 0.842 |
| Soybean (domestic) | 975 | **0.046** | **0.796** | 2.18 | 0.831 |
| Vegetables | 24,415 | 0.145 | 0.527 | 2.18 | 0.834 |
| Fruit | 7,317 | 0.104 | 0.674 | 2.18 | 0.834 |
| Poultry | 11,053 | 0.342 | 0.476 | 1.83 | 0.696 |
| Livestock | 27,938 | 0.270 | 0.370 | 1.82 | 0.739 |
| Aquaculture | 11,484 | 0.387 | 0.421 | 1.97 | 0.628 |

1. **Domestic soybean barely enters the crushing chain** (4.6% to processing, 80% direct food) — once imported beans are targeted-removed to vegetable-oil processing, the domestic bean's "food-bean" position is clear; correspondingly **vegetable-oil products' domestic farm share is only 0.016 yuan/yuan** (lowest of all foods), the oil chain's value-add is essentially decoupled from domestic farmers.
2. **Feature-cropping (veg/fruit/sugar/tuber) sends only 14% to processing**, far below bulk grain's 52% — the marginal room for "whole-chain development" in feature-cropping lies in processing, yet its 54% direct-consumption share means cold-chain/distribution upgrading matters more in the near term than processing. **3.4 trillion of output; chain-building is both the shortfall and the opportunity.**
3. **Cropping's fumin and employment pull is systematically higher than animal husbandry**: fumin **cropping 0.83–0.85 > livestock 0.73 > aquaculture 0.63**; employment (census 96 major-class) cropping 0.20, livestock 0.09 persons/10k yuan. The livestock chain has a low value-added ratio (high feed intermediate share) and is shorter (APL 1.8 vs 2.2).

### 5.3 At-consumption farm share (v3 main caliber, consumer price)

- Fresh/live products **0.60–0.69** yuan/yuan; grain milling 0.41, slaughtered meat 0.36, aquatic processing 0.34, veg/fruit processing 0.32, dairy 0.24, condiments 0.19, refined tea 0.18, convenience food 0.15, sugar 0.15, liquor 0.10, beverage 0.09, **vegetable oil 0.016**.
- The pattern: **each step up in processing depth roughly halves the farm share** — fresh/live 0.60–0.69 → primary processing 0.32–0.41 → deep processing 0.09–0.19. This "declining farm-share curve" is the quantitative baseline for designing farmer-linkage mechanisms: extending the chain does not automatically enrich farmers; it depends on which stage the farmer holds a stake in.

### 5.4 Quintile fumin coefficient (SAM4 distribution view)

Under the IFPRI-style SAM v4 (155 accounts: land factor, three tiers of educated labour, urban-rural × quintile 10 household types, institutional transfers), the household income induced per 1 yuan of **domestic-production** demand for a commodity:

- **Cropping 0.31–0.43** (**soybean 0.43 highest** — high value-added ratio + land-rent factor) > livestock 0.20, fishery 0.20;
- **Soybean commodity caliber only 0.06** yuan/yuan (with import leakage) — the gap between "domestic-production demand" and "commodity demand" for the same commodity is the distributional cost of import dependence;
- The rural quintiles are split proportionally by the household-yearbook income structure (no within-group sectoral difference, the bottom-40% share is a constant ≈16%); distributional differences show up between urban/rural and between commodities.

---

## 6. Macro-Micro Reconciliation

External-validity check: the IO food basket (wide caliber 13.93 trillion + tobacco 0.47 trillion = 14.4 trillion) ÷ the household-survey food-and-tobacco expenditure total (per-capita × resident population = 11.66 trillion) = **1.234**. The IO caliber being systematically higher is expected: it includes imputed self-provisioning value, FISIM allocation, and accounting-balance adjustments; a ratio stable in the **1.2–1.3** band serves as a plausibility red line for updating in later years (`output/reconciliation.csv`).

---

## 7. Data Sources

| Data | Path | Use |
|---|---|---|
| 2023 national IO table | `/root/data/数据/2023投入产出表/b01.xls` (b04 calibration, b02/b03 SUT) | Core foundation |
| CASM baseline balance sheet | `/root/data/CASM/io_impact/output/casm_runs.pkl` | B-layer split weights + import targeting |
| Commodity cost-structure panel | `/root/paper/cost_elasticity/data/panel_*.csv` | B-layer column-split re-arrangement |
| Household Survey Yearbook 2024 | `/root/data/数据/其他宏观数据/中国住户调查年鉴2024/…` | Urban-rural income params + reconciliation |
| Agri-Product Price Survey Yearbook 2024 | `…/3-1全国农产品集贸市场年度价格.xlsx` | v2 by-category markups |
| Census 2020 by-industry employment | `/root/data/数据/其他宏观数据/人口普查年鉴2020/…B0405*.xls` | Employment satellite + urban-rural split structure |
| Statistical Yearbook 2024 calibration | in code | Employment/population/income anchors |

**Data-engineering notes**: the Household Survey Yearbook xls is an encrypted OLE with the Excel default password `VelvetSweatshop`; decrypt via `macrodata.read_enc_xls` (or `io_impact/xlscrypt.py`). In the price yearbook, the **2-x series are producer-price indices (no levels, unused), while 3-1 farm-market annual prices are levels (yuan/kg, used)**. The repo `.gitignore` has a `*.csv` rule, so `output/*.csv` are force-added with `git add -f`.

---

## 8. Limitations and Extensions

**Limitations**:

1. **Accounting, not equilibrium**: fixed coefficients, no factor constraints or substitution; every "pull/induce" is Leontief/SAM accounting; counterfactuals go through CASM + `bridge.py`.
2. **Single-ratio margin allocation**: the food-dollar basket margin allocation (50.9%) is a single ratio (setting the total markup pool); inter-product markup differences are carried by the v3 official structure (setting the pool split); SUT margin stripping is proportional (equal rate across a product's uses), so the difference between resident retail and intermediate use is only calibrated overall via $\kappa$ — the main approximation today.
3. **Employment coefficients** differentiate across major classes but commodities within a class stay homogeneous — interpret down to the class only.
4. **Fumin magnitude depends on the urban-rural split caliber** (census+λ vs uniform ρ); cross-study comparisons must note the caliber; the within-sector uniform-λ wage ratio is a strong assumption.
5. **Sugar crop** uses sugar value as an approximate split weight; the **residual sub-sector** (other cropping, 3.2 trillion, includes tea/tobacco/medicinal herbs/flowers) inherits parent-average tech internally — to break these out, external data must extend `SPLIT_SPEC`.

**Extension interfaces** (data already in the library):

1. **Price-transmission layer**: NDRC purchase-sale prices (2005–2025, ten-day) + CCTV retail prices (1995–2024) → farm-wholesale-retail asymmetric transmission (NARDL/TAR), cross-validating the stage shares here.
2. **Micro-linkage layer**: 8-province, 3,565-household survey + fixed observation points → the share farmers actually capture under different linkage modes, reconciled against the macro shares here.
3. **Counterfactual layer**: CASM scenarios (feature-cropping expansion / soybean expansion / rising away-from-home rate) fed through `bridge.py` two channels → scenario responses of each chain stage and urban-rural income.
4. **County layer**: firm registration + county statistics → landing national chain shares at county level.

---

## 9. File Manifest

**Code** (`/root/data/CASM/casm_py/valuechain/`):

| File | Content |
|---|---|
| `valuechain.py` | Measure-layer core: load_layer / food_dollar / commodity_profiles / farm_share (v1/v2/v3) / quintile_multipliers / reconciliation / group_compare |
| `run_valuechain.py` | Runs the full accounting → `output/*.csv` |
| `macrodata.py` | Other-macro-data reader (yearbook decryption read_enc_xls / farm-market prices market_prices_2023) |

**Docs**: `docs/TECHNICAL_REPORT.en.md` (this file) · `docs/TECHNICAL_REPORT.zh.md` (Chinese) · `构建方法与数据.md` (full technical doc) · `价值链核算报告.md` (results report) · `研究说明.md`

**Outputs** (`output/`, force-added with `git add -f`):

| File | Content |
|---|---|
| `food_dollar.csv` | 2 calibers × 3 baskets × 11 stages |
| `commodity_chains.csv` | 17 agricultural sectors × 14 indicators |
| `farm_share_by_product.csv` / `_v2.csv` / `_v3.csv` | 30-product farm share (v1 pool mean / v2 farm-market pairs / v3 official-structure main caliber) |
| `group_compare.csv` | 5-group scoreboard (bulk grain / feature-cropping / oilseed-soy / livestock-poultry / aquatic) |
| `quintile_fumin.csv` | SAM4 quintile fumin coefficients |
| `reconciliation.csv` | Macro-micro reconciliation (1.234) |

**Reproduction**:

```bash
# Prerequisite (if re-running): CASM baseline → casm_runs.pkl
cd /root/data/CASM/io_impact && python3 run_casm_scenario.py
# This module: full measures + csv
cd /root/data/CASM/casm_py/valuechain && python3 run_valuechain.py
```

Dependency chain: `b01.xls` (fixed) → `casm_runs.pkl` (CASM baseline; changing it auto-updates split weights) → `panel_*.csv` → this module. New dependency: `msoffcrypto-tool` (yearbook decryption).

**Related modules**: `io_impact` (IO/SAM/satellite foundation) · `grid` (gridded crop competition) · `casm_prov` (provincial CASM) · `cge` (agri-food CGE)
