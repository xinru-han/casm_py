# Technical Report: Value-Chain Accounting for China's Agri-Food System

**(CASM value-chain module, base year 2023, commodity-level B-layer with ~221 sectors)**

- Code: `/root/data/CASM/casm_py/valuechain/` (`valuechain.py` / `macrodata.py` / `run_valuechain.py`)
- Base: `/root/data/CASM/io_impact` (2023 IO table → domestication → CASM commodity-level B-layer disaggregation → SAM / two-household model / employment satellite; SAM v4 completed)
- Version: v1.2 (2026-07-09)
- Result tables: `output/*.csv` (8 files)

---

## 1. Introduction and Scope

This module is an **input–output value-chain accounting system** built on top of the CASM (China Agricultural Sector Model) Python port. Rather than positing behavioral equations, it takes a domestic, commodity-level input–output table and uses Leontief/Ghosh accounting to decompose the entire chain — "farm → farm inputs → processing → packaging → transport → wholesale → retail → food service" — to answer three questions:

1. **A China food dollar**: for every 1 CNY of household food expenditure, the value-added decomposition across chain stages (benchmarked against the USDA marketing-bill series), split into food-at-home (FAH) and food-away-from-home (FAFH);
2. **Per-commodity value-chain profiles**: for rice/wheat/corn/soybean/vegetables/fruit/sugar/tubers/livestock/poultry/fishery, each commodity's forward destinations (processing depth), backward multipliers (output/value-added/employment), the "rural-income coefficient" (rural household income induced per 1 CNY of final demand), backward/forward linkages, and the average propagation length (APL);
3. A **specialty vs. staple-grain scoreboard**, plus a quintile distributional view.

**Accounting vs. equilibrium boundary.** All "induced/driven" figures here are accounting quantities in the fixed-coefficient Leontief sense, not general-equilibrium counterfactuals. Counterfactual analysis (prices, factor substitution, constraints) goes through the CASM + `bridge.py` channel and cross-validates with these tables.

## 2. Data Foundation

| Data | Source and use |
|---|---|
| 2023 national IO tables (b01 competitive-type, 211 sectors; b04 non-competitive, 42 sectors) | Core base; producer prices, 10⁴ CNY. b04 calibrates the domestication multiplier bias |
| 2023 Supply–Use Tables (b02/b03, 70 products × 60 industries) | Official margins and product taxes → primary markup structure for farm-share v1.2 |
| CASM baseline commodity balance sheets (`casm_runs.pkl`, 25 commodities) | B-layer disaggregation weights + import targeting; fields QX/QDF/QDL/QDP/QDC/QDS/QM/QE, price P |
| Cost–return panels (`panel_*.csv`, provincial 2023) | Commodity input intensities → B-layer column-split cost restructuring |
| 2020 census employment by industry (Table 4-5, 92 divisions × urban/rural) | Employment satellite structure + urban/rural labor-compensation split |
| Statistical Yearbook 2024 / Household Survey Yearbook 2024 | Three-sector employment totals, urban/rural population, disposable income, wage share (calibration anchors); food & tobacco expenditure (macro–micro reconciliation) |
| Agricultural Product Price Survey Yearbook 2024 (Table 3-1, market prices) | Category-level purchase-basis markup rates (satellite/sensitivity view) |
| Flow-of-funds + SAM v4 (155 accounts) | Quintile rural-income coefficients (land factor, three-tier labor by education, urban/rural × income quintile households, institutional transfers) |

The Household Survey Yearbook xls files are encrypted OLE (Excel default password `VelvetSweatshop`); `macrodata.read_enc_xls` decrypts them via msoffcrypto.

## 3. Construction (Five Layers)

```
Data layer   2023 IO (211) + CASM commodity balances (25) + cost panels + yearbooks + SUT + FOF
   ↓
A layer      Domestication: competitive → approximate non-competitive (imports removed by commodity use)   211 sectors
   ↓
B layer      Commodity split: grains → rice/wheat/corn/other; other crops → soy/oil/cotton/sugar/tuber/veg/fruit/residual   ~221 sectors
   ↓
Satellite    Employment satellite · urban/rural labor-compensation split · two-household Type II · SAM v4
   ↓
Indicators   food dollar · per-commodity profiles · consumer-side farm share · group scoreboard   ← this module valuechain.py
```

The data-to-satellite layers are implemented in `io_impact` (reused, unchanged); the indicator layer is new to this module.

### 3.1 A layer: Domestication (competitive → approximate non-competitive)

The competitive table's intermediate flows $Z$ and final uses $F$ mix in imports; inverting it directly overstates domestic propagation. Two stages:

**(a) Proportional method (default, row-wise):** import share $\mu_i = IM_i / (\sum_j Z_{ij} + \sum_k F_{ik} - EX_i)$, exports assumed fully domestic, $Z^d = (1-\mu)\odot Z$.

**(b) Commodity-targeted method (crop rows, overrides proportional):** commodities whose imports concentrate on a specific use (canonically imported soybean → crushing) cannot be spread proportionally. Each CASM commodity's import value $QM_c P_c$ is targeted by its own use structure: crushing/processing share → the corresponding processing column, feed share → the feed-processing column, food share → household consumption columns — capped by the target cell's total use, with any remainder spread proportionally.

**Key consequence** (crucial for reading the results): in the domestic table the "soybean" row barely flows to vegetable-oil processing (imported soy fills crushing use), so **domestic soybean takes on a food-use profile**. This is not a data error — it is the "domestic-for-food, imported-for-crushing" dual-track structure appearing within the table. Validation: after domestication, aggregating to 42 sectors matches the official non-competitive table within ±4% on multipliers.

### 3.2 B layer: Commodity-level disaggregation (211 → ~221 sectors)

"Grains" is split into 4 sub-sectors and "other crops" into 8. Three ingredients:

- **Output-value shares (column-split base weights):** a sub-sector's share = its CASM commodity output value as a fraction of the parent; the residual sub-sector (other crops: tea/tobacco/medicinal herbs/rubber, not covered by CASM) = parent total output − named-commodity output.
- **Cost restructuring (differentiating key input rows):** the five rows with the largest cross-commodity variation — fertilizer / pesticide / refined petroleum / machinery / agricultural services — are not spread by output share but reallocated by commodity input intensities from the cost panels: $Z_{r,s} = Z_{r,parent}\cdot \frac{inten_{r,s}\,share_s}{\sum_{s'} inten_{r,s'}\,share_{s'}}$, with the difference absorbed by operating surplus to preserve column balance.
- **Row split (destinations) = targeting + RAS:** parent-row flows are allocated across siblings by CASM use (feed column by QDL, processing columns by QDP+QDC, household columns by QDF, export column by QE), with a starting matrix that is a convex combination of targeting weights and output shares (λ=0.85 for positivity), then RAS-balanced to 1e-10.

Validation: B-layer aggregation restores the A layer to 1e-17; row–column balance 5e-11.

### 3.3 Satellite layer: Employment and the two-household Type II model

**Employment coefficients:** 2020 census 96-division employment structure × 2023 official three-sector employment totals, allocated within divisions by labor compensation; $e_i = $ employment$_i$/output$_i$ (10⁴ persons per 10⁴ CNY). Divisions are differentiated (crops 01≈0.20, livestock 03≈0.09, fishery 04≈0.05 persons per 10⁴ CNY); commodities within a division remain homogeneous.

**Urban/rural labor-compensation split:** the rural share of labor compensation for sector $i$ (division $c$) is $sh_i = \frac{r_c\lambda}{1-r_c+r_c\lambda}$, where $r_c$ is the census rural-employment share of that division and $\lambda$ is the relative wage coefficient of resident rural workers, solved by bisection over non-agricultural sectors so that total rural labor compensation hits the income-side anchor (rural population × per-capita disposable income × wage share). Snapshot: λ=0.251, aggregate non-agricultural rural share ρ=16.9%. Agricultural sectors use $r_c$≈0.81 directly (about 20% of agricultural labor compensation accrues to urban-resident workers, which lowers commodity rural-income coefficients from ~1.07 under the old uniform-ρ convention to 0.83–0.85).

**Two-household Type II augmentation:** augment the domestic table $A^d$ with urban- and rural-household rows and columns:

$$A_2 = \begin{pmatrix} A^d & c_u & c_r \\ w_u' & 0 & 0 \\ w_r' & 0 & 0 \end{pmatrix}, \qquad L_2 = (I-A_2)^{-1}$$

where $w_u,w_r$ are labor compensation paid to urban/rural households per unit output, and $c_u,c_r$ are the consumption columns per 1 CNY of urban/rural income (propensity < 1, the remainder leaking to savings). The **rural-income coefficient** ≡ the first $n$ columns of the rural-household row of $L_2$: rural household income induced by 1 CNY of final demand for commodity $j$, cumulated over the full "production → labor compensation → household consumption → reproduction" loop.

## 4. Indicator-Layer Theory (`valuechain.py`)

### 4.1 Stage grouping

The 221 sectors map to 11 stages (`stage_of`, by GB code prefix + name keywords, top-down priority): farm production (01–05), farm inputs (fertilizer/pesticide/machinery/veterinary/feed), food processing (13017–15031, **excluding tobacco**), packaging, transport & storage, wholesale (51), retail (52), food service, energy, finance & insurance, other.

### 4.2 The food dollar (chain decomposition of 1 CNY of household food spending)

**Food final-product scope:** edible farm sectors (01–04, excluding cotton/forest products/agricultural services) + food-processing sectors. The broad scope includes alcohol/beverages/refined tea; the narrow scope excludes them; neither includes tobacco.

**Basket construction** (domestic producer prices):

- **FAH (at home):** the household food-commodity consumption columns + allocated trade-and-transport margins. In the producer-price table, the wholesale/retail/freight/storage margins households pay appear as consumption of those service sectors; the food-attributable portion is allocated into the basket by share:
  $$\text{allocation share} = \frac{\text{household food-commodity consumption}}{\text{household goods consumption (GB code} \le 43)} = 50.9\%$$
  (the same margin-allocation logic as the USDA marketing bill).
- **FAFH (away):** the full household consumption column of food-service sectors.

**Decomposition formula:** for basket vector $f$, the value added induced in each sector is $w = \hat v (I-A^d)^{-1} f$, with $\hat v = \widehat{TVA/GO}$. The stage share = $\sum_{i\in\text{stage}} w_i / \sum_i f_i$; the **import & tax leakage** = $1 - \sum_i w_i/\sum_i f_i$ (the import-removed portion of the domestic table + statistical residual).

### 4.3 Per-commodity profiles (17 agricultural sectors)

| Indicator | Formula |
|---|---|
| Output multiplier | $\sum_j L_{ji}$, $L=(I-A^d)^{-1}$ (Type I) |
| Value-added multiplier | $(v'L)_i$ |
| Rural-income coefficient | rural-household row, column $i$ of $L_2$ (§3.3) |
| Employment coefficient | $(e'L)_i$ |
| Backward linkage | column sum / mean |
| Forward linkage | row sum / mean of the Ghosh inverse $G=(I-B)^{-1}$, $B=\widehat{GO}^{-1}Z$ |
| Forward APL | $\dfrac{\sum_j [G(G-I)]_{ij}}{\sum_j (G-I)_{ij}}$, mean propagation steps to final use |
| Destination structure | to-processing / of-which-feed / other-intermediate / direct-household / export / other-final |

### 4.4 Consumer-side farm share (30 food final products)

Domestic agricultural value added embodied in 1 CNY of final demand for product $j$: $FS_j^{prod} = \sum_{i\in\text{farm}} (\hat v L)_{ij}$, converted to consumer prices as $FS_j^{cons} = FS_j^{prod}/(1+m)$. The markup rate $m$ coexists in three variants:

- **v3 official structure (v1.2 primary):** SUT food-group official margin shares converted to basic-price markups $m^{rel}_g = r^{mg}_g/(1-r^{mg}_g-r^{tp}_g)$ (crops 7.9% / livestock 4.6% / fishery 8.6% / primary processing 13.8% / food manufacturing 17.7% / alcohol-beverage-tea 31.2%), then scaled by κ=1.787 to calibrate to the household food margin pool (household retail markups being ~1.8× the all-use average, a sensible direction);
- **v1 pool average 21.2%** (consistent with IO totals, legacy);
- **v2 market price pairs** (market-purchase context): market price ÷ CASM farm price → vegetables 165%, fruit 393%, soybean 65%; the gap from the IO average reflects that IO consumption includes self-provisioning (zero markup), implying a self-sufficiency dilution factor β=0.334.

## 5. Results

### 5.1 The China food dollar

2023 household food consumption (IO scope, including alcohol/beverages/tea, excluding tobacco) totals **13.9 trillion CNY** (FAH 10.5 tn + FAFH 3.4 tn). Value-added attribution per 1 CNY of spending:

| Stage | FAH (at home) | FAFH (away) | Total |
|---|---:|---:|---:|
| **Farm production** | **0.452** | 0.213 | 0.393 |
| Farm inputs | 0.024 | 0.011 | 0.021 |
| Food processing | 0.115 | 0.078 | 0.106 |
| Packaging | 0.008 | 0.007 | 0.008 |
| Transport & storage | 0.035 | 0.025 | 0.033 |
| Wholesale | 0.049 | 0.026 | 0.043 |
| Retail | 0.089 | 0.035 | 0.076 |
| Food service | 0.003 | **0.367** | 0.093 |
| Energy | 0.025 | 0.022 | 0.024 |
| Finance & insurance | 0.030 | 0.024 | 0.028 |
| Other | 0.091 | 0.091 | 0.091 |
| Import & tax leakage | 0.081 | 0.101 | 0.086 |

**Reading.** China's at-home food dollar returns a farm share of **45.2 cents**, far above the U.S. farm share (~14 cents) — driven by three structural factors: a high share of fresh-produce consumption, short processing/marketing chains, and a low eat-out rate. This is the benchmark reading of the "chain-lengthening" of China's agri-food system. Away-from-home, farming captures only 21.3 cents while food service takes 36.7 — so as the eat-out rate rises (FAFH is currently 24.6% of food spending, vs. ~55% in the U.S.), **the aggregate farm share will structurally decline**. Distribution stages together are ~15 cents, an overall markup rate of 21.2%.

### 5.2 Per-commodity value-chain profiles

| Commodity | Output (10⁸ CNY) | To processing | Direct household | Forward APL | Rural coeff.* |
|---|---:|---:|---:|---:|---:|
| Rice | 6,012 | 0.614 | 0.114 | 2.11 | 0.852 |
| Wheat | 3,716 | 0.606 | 0.101 | 2.11 | 0.848 |
| Corn | 8,543 | 0.401 (mostly feed) | 0.024 | 2.15 | 0.842 |
| Soybean (domestic) | 975 | **0.046** | **0.796** | 2.18 | 0.831 |
| Vegetables | 24,415 | 0.145 | 0.527 | 2.18 | 0.834 |
| Fruit | 7,317 | 0.104 | 0.674 | 2.18 | 0.834 |
| Sugar crops | 647 | 0.254 | — | 2.16 | 0.834 |
| Poultry | 11,053 | 0.342 | 0.476 | 1.83 | 0.696 |
| Livestock | 27,938 | 0.270 | 0.370 | 1.82 | 0.739 |
| Aquaculture | 11,484 | 0.387 | 0.421 | 1.97 | 0.628 |

\* Rural household income (CNY) induced per 1 CNY of final demand (two-household Type II).

**Three structural findings:**

1. **Domestic soybean barely enters the crushing chain** (4.6% to processing, ~80% consumed directly as food) — after imported soy is targeted to oil processing, domestic soybean's "food-use" profile appears clearly. Correspondingly, **the domestic farm share of vegetable-oil products is only 0.017 CNY per CNY** (the lowest among all foods) — the oilseed chain's value added is essentially decoupled from domestic farmers, distributional evidence of import dependence.
2. **Specialty crops (vegetables/fruit/sugar/tubers) send only 14% to processing**, far below the 52% for staple grains — the marginal room for "whole-chain development" policy in specialty sectors lies in processing; but their 54% direct-consumption share means cold-chain and distribution upgrading matter more immediately than processing.
3. **Crop farming's rural-income and employment pull is systematically higher than animal husbandry:** rural coefficient 0.83–0.85 vs. poultry/livestock 0.70–0.74 and fishery 0.63; employment coefficient ~0.20 persons/10⁴ CNY for crops vs. 0.09 for poultry/livestock and 0.05 for fishery. Animal chains have lower value-added rates (high feed intermediate share) and shorter chains (APL 1.8 vs. 2.2), so each 1 CNY of final demand leaves less income and employment to rural households.

### 5.3 The declining farm-share curve (v3 official-structure basis)

- Fresh farm products: **0.60–0.69 CNY per CNY** (crop markup 14.1%, livestock 8.2%, fishery 15.4%)
- Milled grains 0.41, slaughtered meat 0.36, processed aquatic 0.34, processed veg/fruit 0.32, dairy 0.24, condiments 0.19, refined tea 0.18, convenience foods 0.15, sugar 0.15, alcohol 0.10, beverages 0.09, **vegetable oil 0.016**
- Regularity: **each additional processing level roughly halves the farm share** (fresh 0.60–0.69 → primary processing 0.32–0.41 → deep processing 0.09–0.19). The "declining farm-share curve" is the quantitative baseline for farmer-linkage mechanism design — extending the chain does not automatically enrich farmers; what matters is which stage farmers hold a stake in.

### 5.4 Specialty vs. staple scoreboard

| Group | Output (10⁸ CNY) | VA multiplier | Rural coeff. | Empl. (persons/10⁴ CNY) | APL | To processing |
|---|---:|---:|---:|---:|---:|---:|
| Staple grains | 18,827 | 0.947 | 0.847 | 0.200 | 2.13 | 0.522 |
| Specialty crops (veg/fruit/sugar/tuber) | 34,403 | 0.953 | 0.834 | 0.197 | 2.18 | 0.141 |
| Oilseeds & soybean | 2,256 | 0.957 | 0.830 | 0.196 | 2.20 | 0.058 |
| Poultry & livestock | 38,992 | 0.934 | 0.727 | 0.092 | 1.82 | 0.290 |
| Fishery | 16,181 | 0.946 | 0.633 | 0.052 | 1.94 | 0.327 |

Specialty crops (3.4 trillion) already dwarf staple grains (1.9 trillion) in scale, with comparable per-unit rural-income and employment pull; their weakness is not "efficiency per CNY" but the **chain-lengthening rate** (14% to processing vs. 52%) and the associated price-volatility exposure.

### 5.5 The SAM4 quintile distributional view

Under the IFPRI-style SAM v4 (155 accounts), rural household income induced per 1 CNY of **domestic-production** demand: crop commodities give rural households 0.31–0.43 CNY (**soybean highest at 0.43** — high value-added rate plus the land-rent factor), while livestock/fishery give only 0.20 CNY. On the commodity basis (including import leakage), soybean's rural income drops to 0.06 CNY per CNY — the gap between "domestic-production demand" and "commodity demand" for the same commodity is precisely the distributional cost of import dependence. Within-rural quintiles are apportioned by the yearbook income structure; distributional differences show up between urban/rural and across commodities.

### 5.6 Macro–micro reconciliation (external validity)

IO food basket (including alcohol/beverages/tea 13.93 tn + tobacco 0.47 tn) ÷ household-survey food & tobacco expenditure (11.66 tn) = **1.234**. The IO scope being systematically higher is expected (self-provisioning imputed value, FISIM allocation, accounting-balance adjustments); a ratio stable in the 1.2–1.3 band serves as a plausibility guardrail for future-year updates.

## 6. Validation (all passed)

| Check | Tolerance |
|---|---|
| b01/b04 row–column balance, Leontief restoration, price-model restoration | 1e-15 |
| Post-domestication 42-sector aggregate vs. official non-competitive multipliers | ±4% |
| B-layer aggregation restores A layer | 1e-17 |
| B-layer row–column balance | 5e-11 |
| Full-account SAM balance | 1e-15 |
| food-dollar shares sum (incl. leakage term) | =1 |

## 7. Limitations and Scope Statements

1. **Accounting, not equilibrium:** fixed coefficients, no factor substitution; all "induced/driven" figures are Leontief-accounting quantities; counterfactuals go through CASM + `bridge.py`.
2. **Employment coefficients** are differentiated across divisions (census 96 divisions) but homogeneous within a division; interpret to the division level only.
3. **Rural-income coefficient magnitude depends on the urban/rural split convention** (census+λ vs. uniform ρ) — flag the convention in cross-study comparisons; a uniform within-sector urban/rural wage ratio λ is a strong assumption.
4. **Markup v3 is an official structure:** the SUT margin stripping uses the proportional method (uniform rate across uses within a product); household retail exceeding the all-use average relies on the overall κ=1.79 calibration; the v2 price pairs carry composition error (market-price Fuji apple vs. all fruit) and serve as a market-purchase reference.
5. **Sugar crops** use the refined-sugar (SUGA) value as an approximate split weight (aliased inside `load_layer`, without altering the shared io_impact code).
6. **The residual sub-sector** (other crops, 3.2 tn) contains tea/tobacco/medicinal herbs/flowers not covered by CASM and inherits the parent's average technology; itemizing them requires external data to extend `SPLIT_SPEC`.
7. **Food scope:** the broad scope includes alcohol/beverages/tea and excludes tobacco; it is not directly comparable to the household-survey "food & tobacco" category (the IO scope also includes self-provisioning and FISIM differences).

## 8. Reproduction Guide

```bash
# Prerequisite (rerun if needed): CASM baseline → casm_runs.pkl
cd /root/data/CASM/io_impact && python3 run_casm_scenario.py
# This module: full indicator set + 8 csv + AFS summary
cd /root/data/CASM/casm_py/valuechain && python3 run_valuechain.py
```

Dependency chain: `b01.xls/b04.xls` (fixed) → `casm_runs.pkl` (CASM baseline; changing the baseline auto-updates split weights) → `panel_*.csv` (cost panels) → this module. New dependencies: `macrodata.py` (yearbook decryption / market prices), `msoffcrypto-tool`.

**Outputs (`output/`):** `food_dollar.csv` (2 scopes × 3 baskets × 12 stages), `commodity_chains.csv` (17 sectors × 14 indicators), `farm_share_by_product.csv` (v1 dual price basis), `farm_share_by_product_v2.csv` (purchase basis), `farm_share_by_product_v3.csv` (official structure, primary), `quintile_fumin.csv` (SAM4 quintiles), `reconciliation.csv` (macro–micro), `group_compare.csv` (5-group scoreboard).

## 9. Extension Interfaces (data already on hand)

1. **Price-transmission layer:** NDRC procurement/sales prices + CCTV retail prices → farm–wholesale–retail asymmetric transmission (NARDL/TAR), cross-validating with stage shares;
2. **Micro-linkage layer:** 8-province 3,565-household survey + fixed observation points → farmers' actual shares under different linkage modes, reconciled with the macro shares;
3. **Counterfactual layer:** CASM scenarios (specialty expansion / soybean expansion / rising eat-out rate) fed through `bridge.py` → scenario responses of chain stages and urban/rural income;
4. **County layer:** firm registration + county statistics → mapping national chain shares down to counties.
