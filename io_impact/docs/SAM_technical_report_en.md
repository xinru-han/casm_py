# China Agri-Food Social Accounting Matrix (AFS-SAM 2023) — Technical Report

> Module path: `/root/data/CASM/io_impact/`
> Base year: 2023　　Unit: 10,000 CNY (10⁴, internal); reported here in 亿 (10⁸) / 万亿 (10¹²) CNY
> Benchmark standard: IFPRI standard agri-food-system SAM (Vietnam 2023 version, 109 accounts)
> Full row–column balance precision: **1×10⁻¹⁴** (machine-precision level)

---

## Abstract

This report documents the theory, data, construction procedure and results of the **Social Accounting Matrix (SAM)** inside the CASM economic-impact-assessment module. A SAM organizes all of an economy's transactions in a given year — production, factor distribution, institutional receipts and outlays, saving–investment, foreign trade — into a single square matrix in which *every cell is one transaction, rows are receipts, columns are payments, and each account's row sum identically equals its column sum*. It is simultaneously a complete extension of Input–Output (IO) analysis (endogenizing factors and institutions) and the data foundation of a Computable General Equilibrium (CGE) model.

The module delivers **two generations of SAM**:

| Version | Script | Accounts | Base table | Role |
|---|---|---|---|---|
| **v3** | `sam.py` | n+9 (n=211 or B-layer split) | b01 competitive IO table (211 sectors) | Production×factor×institution lite version, SAM multipliers |
| **v4** | `sam4.py` | **155** (60 activities + 70 commodities + …) | b02/b03 supply–use tables | **IFPRI-standard AFS-SAM**: activity/commodity separation, disaggregated factors, quintile households |
| v4-ag-split | `sam4_agsplit.py` | **177** | v4 + CASM crops | Agricultural activity/commodity each split into 12 crops, linked to CASM scenarios |

Headline results: the v4 SAM has 155 accounts, a total matrix flow of 1,115.1 trillion CNY, and full-account balance to 1×10⁻¹⁴; after the agricultural split, 177 accounts remain balanced to 5×10⁻¹⁴. The agri-food system's GDP share is 10.6% (attribution basis) / 13.1% (sector basis), consistent with the literature range.

---

## 1. Theory of SAM Construction

### 1.1 Why a SAM is needed

The partial-equilibrium CASM answers only "how much does agriculture produce and at what price." It cannot answer three distributional questions:

1. **Inter-industry ripple**: how much food-processing, catering, transport and fertilizer output does an agricultural expansion induce? (IO multipliers can answer this.)
2. **Factor distribution**: of the new value added, how much accrues to labor, to land, to capital? (Requires factor accounts.)
3. **Institutional distribution**: how do those factor incomes flow to urban/rural households of different income groups, to enterprises, to government? How large is the consumption→income→re-production induced loop? (Requires institutional accounts + endogenous closure.)

An IO table stops at "production × production" and answers only Q1. A SAM adds the **factor** and **institution** rows/columns, answering Q2 and Q3. It is the necessary data structure on the path from the Leontief quantity model, to the SAM-multiplier model, to a full CGE.

### 1.2 Accounting convention (IFPRI basis)

A SAM is an N×N square matrix `S` where **rows = receipts, columns = payments/expenditures**. Element `S[i,j]` is the amount account j pays to account i. The core identity is that every account **balances**:

```
Σ_j S[i,j]  =  Σ_j S[j,i]      for every account i
(row sum: total receipts of i)  (col sum: total outlays of i)
```

This identity is not "fitted"; it is the definition of economic accounting: any payment is some other account's receipt, and any account's inflow equals its outflow (the difference going to saving). A SAM's "balance" is the numerical verification of this identity.

The module strictly follows the **IFPRI standard SAM price and account conventions**:

- **Activity–commodity separation.** An *activity* is a producer (the "agriculture" industry); a *commodity* is a product (the "agricultural product" good). One activity can make several commodities; one commodity can be produced by several activities. This is the "Supply–Use Table (SUT)" framework, closer to the raw form of official statistics than a traditional symmetric IO table.
- **Basic vs purchaser prices.** Commodity rows collect from users at **purchaser prices**; commodity columns pay domestic activities at **basic prices**, with **product taxes (stax)**, **tariffs (mtax)** and **trade-and-transport margins (margins→trc)** itemized separately. Purchaser price = basic price + net product tax + trade/transport mark-up; these three blocks are explicitly stripped into dedicated accounts, so taxes and distribution costs never contaminate the production technology coefficients.
- **Factor accounts** sit between activity columns (activities pay factors) and institution rows (factors pay institutions), implementing the two-step "production creates factor income → factor income is distributed to institutions."
- **The savings–investment account (s-i)** is the overall closure item: each institution's saving = income − expenditure, all pooled into s-i, which then funds investment demand. Saving uses a **residual method**, making the whole table balance automatically.

### 1.3 Mathematical structure of the three-layer transmission

Once built, SAM multiplier analysis is the generalization of the IO Type II multiplier:

```
Partition accounts into endogenous (endo: activities, commodities, factors, households, enterprises)
and exogenous (exo: government, s-i, RoW, taxes)
Endogenous expenditure-share matrix:  Ã = S_endo / colsum(S_endo)
SAM multiplier matrix:                M = (I − Ã)⁻¹
Exogenous injection z (e.g. CASM agricultural final-demand shock Δf) → change in all endogenous incomes Δy = M·z
```

`M` carries two loops beyond the Leontief inverse: **factor→household→consumption→re-production** (Type II induced), and **capital→enterprise→property income→household** (SAM-specific). This lets a report output simultaneously "agricultural expansion → sectoral output + three-tier labor / land / capital factor income + ten household-group incomes."

---

## 2. Account Structure

### 2.1 v4 SAM: 155 accounts

| Category | Count | Accounts |
|---|---|---|
| Activity | 60 | `a-agriculture`, `a-forestry`, …, `a-public-admin` (60 sectors aggregated from GB/T divisions) |
| Commodity | 70 | `c-agri-products`, `c-forestry-products`, … (70 products in the supply table) |
| Trade & transport margin | 1 | `trc` (margins pooling account) |
| Factor | 5 | `flab-l/m/h` (low/medium/high-skill labor), `flnd` (agricultural land), `fcap` (capital) |
| Household | 10 | `hhd-u1..u5` (urban quintiles), `hhd-r1..r5` (rural quintiles) |
| Enterprise | 1 | `ent` |
| Government | 1 | `gov` |
| Tax | 4 | `stax` (product/turnover tax), `mtax` (tariff), `atax` (other net production tax), `dtax` (direct tax) |
| Capital account | 1 | `s-i` (saving–investment) |
| Inventory | 1 | `dstk` |
| Rest of world | 1 | `row` |
| **Total** | **155** | |

### 2.2 v4-ag-split: 177 accounts

`a-agriculture` (1 activity) is split into 12 sub-activities, and `c-agri-products` (1 commodity) into 12 sub-commodities:

```
rice / wheat / maize / other-grain / soybean / oilseed / cotton / sugar / tuber / vegetable / fruit / other-crop
```

The crop definitions match CASM (and the IO-Impact B layer); each sub-crop maps to a set of CASM/SPAM commodities (e.g. soybean↔SOYS, other-grain↔BARL+SORG+OTGR). After the split: 155 − 2 + 24 = **177** accounts.

### 2.3 v3 SAM: n+9 accounts (comparison version)

`sam.py` is built on the symmetric 211-sector competitive IO table, with accounts being n production sectors + `LAB_U/LAB_R` (urban/rural labor) + `CAP` + `HH_U/HH_R` (urban/rural households) + `ENT/GOV/KAP/ROW`. It does not separate activity/commodity, nor disaggregate skill and quintiles, but it preserves the sector-specific labor split ("agricultural compensation accrues to rural"), serving as a lite comparison for v4 and a quick SAM-multiplier tool.

---

## 3. Data Sources

| Data block | Source | Script |
|---|---|---|
| Activity×commodity make / use / margins / product tax | 2023 national supply table b02 + use table b03 (official Margins/TP columns) | `sut.py` |
| Tax by industry and by type (VAT / consumption / corporate income / personal income) | China Taxation Yearbook 2024 table 1-3 (2023, by industry × tax type) | `taxes.py` |
| Tariffs, export rebates | China Fiscal Yearbook 2024 (tariff 259.09 bn, export rebate −1712.19 bn) | `taxes.py` |
| Urban/rural quintile income | China Household Survey Yearbook 2024, tables 1-2-4 / 1-3-4 | `hh_quintile.py` |
| Urban/rural quintile consumption | Statistical Yearbook 2024 provincial Engel-curve fit (no quintile-consumption table exists; approximation stated) | `hh_quintile.py` |
| Three-tier education labor | Labor Statistics Yearbook 2024 table 1-38, educational composition by industry (MinerU OCR + manual transcription, `YB138`) | `factors.py` |
| Agricultural land factor | National agricultural cost–benefit compendium (crop-level land-rent share, 1.96 trillion) | `factors.py` |
| Inter-institution transfers (property income / social security / income tax) | Flow-of-Funds non-financial transactions 2022 (scaled to 2023 by nominal GDP) + urban/rural income-source composition 2023 | `fof.py` |
| Employment structure / rural share | 2020 Population Census Yearbook table 4-5 (GB two-digit divisions, 10% long-form sample) × 2023 official three-sector employment totals | `census_emp.py` |
| Encrypted yearbook reading | Taxation/household yearbook Excel default password `VelvetSweatshop` decryption | `xlscrypt.py` |

---

## 4. Construction Procedure (block by block)

Following the execution order of `sam4.build_sam4()`, each matrix block's filling logic is described below.

### 4.1 Supply–use foundation (`sut.py`)

1. From b02, read the make matrix `V` (70 products × 60 activities, basic-price domestic output), imports `IM`, product tax `TP`, trade-transport margins `MG`, purchaser-price supply total `SUP`.
2. From b03, read the purchaser-price use matrix `U_pur` (intermediate use), final-use columns (`FU101` rural consumption / `FU102` urban consumption / `FU103` government / `FU201`+`FU202` investment+inventory / `EX` exports), and value-added blocks by industry (`VA001` labor compensation / `VA002` net production tax / `VA003` depreciation / `VA004` operating surplus).
3. **Purchaser→basic price stripping**: for each product row, compute the margin rate `r_mg` and product-tax rate `r_tp` proportionally, and strip any purchaser-price column into (basic price, margins, product tax).
4. **Four self-checks** (all pass, see results): ① purchaser-price supply = basic-price domestic + imports + tax + margins; ② margins net to zero (negative margins of trade/transport products = sum of positive margins across products); ③ industry total input = intermediate input + value added; ④ product supply = product use.

### 4.2 Production and commodity blocks

```
S[c, a] = U_pur          # commodity→activity: intermediate use (purchaser price)
S[a, c] = Vᵀ             # activity←commodity: domestic supply (basic-price make)
S[row, c] = IM           # imports→commodity
S[mtax, c] = tariff      # tariffs
S[stax, c] = TP − tariff # net product tax (tariff removed, since itemized separately)
S[trc, c] = max(MG, 0)   # positive margins → trc account
S[c, trc] = −min(MG, 0)  # trc → trade/transport commodities (negative margins)
```

The commodity column (payer) = domestic activity basic price + imports + product tax + tariff + margins, identically equal to purchaser-price supply; the commodity row (receiver) collects from all users at purchaser prices.

### 4.3 Activity columns: factors and production taxes

An activity column's payments = intermediate goods (filled in 4.2) + three-tier labor + land + capital + other net production tax:

- **Land split**: from the "labor compensation + capital surplus" of the agricultural activity (a-agriculture), the land factor `flnd` is carved out by the land-rent share from the cost–benefit compendium (22.5% × agricultural total input, capped at 90% of agricultural factor payments), and that activity's labor and capital are proportionally shrunk to avoid double counting (statistically, rent is embedded in mixed income). Total land factor = 1.96 trillion CNY.
- **Three skill tiers**: labor compensation `VA001` is split into low/medium/high tiers by each activity's educational composition. That composition comes from Labor Statistics Yearbook 2024 table 1-38 (official-division basis preferred, e.g. agriculture low=93%, finance high=80%, education high=78%); each activity aggregates by employment-weighting its GB two-digit prefixes, then normalizes.
- **Capital** = depreciation + operating surplus; **atax** (other net production tax) = `VA002`, negative for agriculture (=subsidy), sign preserved.

### 4.4 Factor → institution

**Urban/rural allocation of labor** uses a two-step "structure + level" calibration:
- Agricultural labor is allocated directly by census resident basis (rural ≈ 81%);
- Non-agricultural labor introduces a rural relative-wage coefficient λ, calibrated by bisection to the "total rural-household wage income" (from urban/rural income-source composition 2023).
- Each labor tier's urban/rural income is then distributed to the 10 households by quintile "wage-income share";

**Land** income is allocated by agricultural resident share (rural 81% / urban 19%), within-group by operating net income (≈ income) quantile; **capital** income initially all accrues to enterprise `ent`.

### 4.5 Institutional transfers and direct taxes

- **Property income** (enterprise→household): from the flow-of-funds household source, split urban/rural by the property-net-income total in the income-source composition, within-group by income^1.5 quantile (property income skews to higher-income groups).
- **Transfer income** (government→household): social-security benefits + social assistance, split urban/rural by transfer-net-income total, within-group per-capita equal.
- **Direct tax** (household→dtax→government): personal income tax by income² progressive quantile, social-security contributions by wage-income quantile; corporate income tax `cit` → dtax. The four tax types (stax/mtax/atax/dtax) each aggregate and remit to government.

### 4.6 Household consumption

Predict each group's average propensity to consume (APC) and food share from quintile Engel curves, then use a food/non-food bridge to decompose the urban/rural consumption totals (household-survey basis: urban 32,994 CNY, rural 18,175 CNY) across the 70 commodity columns, rescaled to preserve the urban/rural food total.

### 4.7 Government / investment / inventory / RoW

Government consumption, investment, inventory and exports are read from the corresponding final-use columns of b03; the trc account receives margins and pays trade/transport commodities; row receives imports and pays exports.

### 4.8 Residual saving closure (the key to automatic balance)

In the final step, for each household, enterprise, government and RoW account, its saving (→ s-i row) is set equal to that account's row sum − column sum. This step **algebraically guarantees** that every institutional account balances; and since every other flow in the table is already double-entered, the s-i account's own row and column also automatically balance. Therefore **no cross-entropy / RAS final balancing of the whole table is needed** — the v4 SAM is inherently balanced to 1×10⁻¹⁴ (floating-point machine precision).

### 4.9 Agricultural crop split (`sam4_agsplit.py`)

Splitting `a-agriculture` and `c-agri-products` each into 12 crops requires splitting both columns (input structure) and rows (sales/use destination):

- **Weights**: CASM base-year output × price = each crop's output-value share; import columns by crop import value; "other-crop" absorbs the parent residual.
- **Column split (inputs)**: general input rows ∝ output-value share; the chemical-products row is rearranged by each crop's "fertilizer + pesticide" intensity (`costdata.py`); the `flnd` row by each crop's land-rent intensity.
- **Row split (use destination)**: targeting + RAS. Feed use → a-livestock, processing use → a-agri-food-processing / a-food-manufacturing, food use → 10 household columns, exports → row column; CASM use structure (QDL feed / QDP+QDC processing / QDF food / QE exports) and output-value shares are blended at λ=0.85 as the RAS seed, iterated to both row and column targets.
- **Final balance**: the cost-rearrangement discrepancy of a-sub-activity columns is absorbed by capital surplus `fcap` (sibling conservation); the small residual of c-sub-commodity rows after RAS is absorbed by inventory `dstk`. The full SAM stays balanced to 5×10⁻¹⁴ after the split.

---

## 5. Results

### 5.1 SUT foundation self-check (`sut.py`)

| Check | Relative error | Verdict |
|---|---|---|
| Purchaser-price supply identity | 2.4×10⁻¹⁵ | pass |
| Margins net to zero | 7.8×10⁻¹⁶ | pass |
| Industry total-input balance | 2.8×10⁻¹⁵ | pass |
| Make column sum = total input | 8.9×10⁻¹⁴ | pass |
| Product supply = use | 4.3×10⁻¹⁶ | pass |

Key quantities: total trade-transport margins 26.33 trillion CNY (mostly wholesale 35% + retail 34% + road transport 19%); agricultural-product domestic output 8.71 trillion, imports 0.81 trillion, margin rate 7.2%, product-tax rate 1.1%.

### 5.2 v4 SAM headline results (`sam4.py`)

- **Scale**: 155 accounts, total matrix flow **1,115.1 trillion CNY**.
- **Balance**: worst-account relative error **4.8×10⁻¹⁴** (`s-i`), all others at the 10⁻¹⁴ level — machine-precision balance.
- **Tax totals**: product/turnover tax stax 7.17 tn, tariff mtax 0.26 tn, other net production tax atax 3.19 tn, direct tax dtax 5.63 tn.
- **Total land factor**: 1.96 trillion CNY.
- **Household saving** (100M CNY, urban u1–u5 / rural r1–r5):

  | | Q1 | Q2 | Q3 | Q4 | Q5 |
  |---|---|---|---|---|---|
  | Urban | 18,370 | 26,788 | 36,509 | 51,487 | 92,027 |
  | Rural | 1,074 | −544 | −1,210 | −1,679 | −1,258 |

  Rural mid/high-income groups show negative saving, reflecting the relatively high survey-based rural consumption/income ratio (survey-consumption vs national-accounts caliber difference; see limitations).

### 5.3 Factor and household structure (`factors.py` / `hh_quintile.py`)

- **Skill tiers** (low/med/high): agriculture 93/5/1, finance 8/11/80, education 12/9/78, building construction 73/13/14 — tiers align with intuition.
- **Agricultural land factor share**: 22.5% of total cost (≈ output value).
- **Ten households** (per-capita income/consumption/saving rate/food share): urban u1 income 17.5k, u5 income 110.6k; rural r1 income 5.3k, r5 income 50.1k. Food share ranges from urban u5's 24% to rural r1's 34%, consistent with Engel's law. Total household consumption 39.44 trillion CNY (survey basis, below the national-accounts household final consumption of ~53 trillion, as expected).

### 5.4 Tax cross-validation (`taxes.py`)

Industry-level VAT 6.95 tn + consumption tax 1.63 tn = 8.59 tn; the gap vs the b02 product-tax TP total of 7.43 tn is the export-rebate and caliber difference; corporate income tax 4.13 tn, personal income tax 1.50 tn; total tariff allocation 0.259 tn (of which agricultural products 9.5 bn).

### 5.5 Agricultural-split results (`sam4_agsplit.py`)

After the split, **177 accounts**, balanced to 4.8×10⁻¹⁴. Sub-commodity supply and import share:

| Sub-commodity | Supply (tn) | Import share |
|---|---|---|
| c-rice | 0.641 | 0% |
| c-maize | 0.952 | 5% |
| c-soybean | 0.678 | **83%** |
| c-vegetable | 2.681 | 0% |

The 83% soybean import dependence matches reality closely and is the key structural quantity for linking this module to CASM soybean scenarios.

### 5.6 Agri-food-system GDP (`afs.py`)

- **Attribution basis** (food final-demand induced): 13.79 trillion CNY, 10.6% of GDP;
- **Sector basis**: 13.1% (see README);
- **Hypothetical-extraction core AFS**: extracting core agri-food sectors, total economy-wide output loss 45.01 trillion (13.3%).

All three calibers fall within the literature range of 10–13% for the agri-food system's share of total economic activity.

---

## 6. CASM Scenario Linkage (`impact_sam4.py`)

Once built, the SAM serves as a **downstream, one-way** impact-assessment foundation for CASM's agricultural partial-equilibrium results:

1. **Double-counting-proof shock caliber**: CASM's output/consumption/trade/price are simultaneous results of the same equilibrium, so only the final-demand identity components are taken:
   ```
   Δf = (Δfood QDF + Δexport QE + Δstock STV − Δimport QM) × base-year price
   feed / processing / seed / waste = intermediate use → propagated automatically by the SAM multiplier, not entering Δf
   ```
2. **Injected into domestic activity accounts** (not commodity accounts), so the commodity account's fixed import share does not leak import-substitution demand abroad.
3. The **SAM multiplier** M transmits the shock → outputs sectoral activity output, three-tier labor / land / capital factor income, ten-household income, and endogenous tax base.

**Example (soybean-expansion scenario, area +8%/yr, maize −1%/yr, 2035)**:
- Shock: soybean +84.7 bn, maize −53.1 bn;
- Activity output: soybean +86.4 bn, maize −59.2 bn, with downstream ripples to real estate +4.5 bn, agri-food processing +3.0 bn, etc.;
- Factor income: low-skill labor +19.5 bn, land +14.8 bn, capital +6.0 bn — the land factor benefits markedly, consistent with soybean's land-intensive character;
- Households: urban total +26.3 bn, rural +16.0 bn, with the top-income group (Q5) gaining the most.

---

## 7. Known Limitations and Approximations (honest list)

| Item | Issue | Handling |
|---|---|---|
| Skill tiers | No official education×industry cross-table | Upgraded to Labor Statistics Yearbook 1-38 division basis, but within-division still needs prefix-employment weighting (weak approximation) |
| Quintile consumption | Yearbook has no quintile-consumption table | Provincial Engel-curve cross-sectional fit and extrapolation (approximation stated) |
| Negative rural high-income saving | Household-survey consumption/income caliber | Reflects survey vs national-accounts caliber difference, not a modeling error; household consumption can be scaled overall to national-accounts if needed |
| Institutional transfers | Flow-of-funds only through 2022 | Scaled to 2023 by nominal-GDP ratio, structure assumed unchanged |
| Tariff allocation | No crop-level tariff rates | Uniformly allocated by import-value structure (approximation) |
| Whole-table final balancing | No cross-entropy / RAS full-table balancing | The residual-saving method already balances the whole table to machine precision, so no extra RAS is needed (local RAS is applied inside the agricultural-split block) |
| Fixed coefficients | SUT technical coefficients are a 2023 snapshot | Reliable for short-term (1–3 yr) impact assessment; long-term needs RAS updates or cautious interpretation; the module gives an accounting-sense "induced/corresponding" figure, not general equilibrium (wages/factor prices are not endogenous; upgrade to CGE if required) |

---

## 8. File Manifest and Reproduction

| File | Responsibility |
|---|---|
| `sut.py` | Supply–use data layer (b02/b03 → make/use/margins/tax, four self-checks) |
| `taxes.py` | Tax by industry × type (Taxation Yearbook) + tariff/export rebate (Fiscal Yearbook) |
| `factors.py` | Agricultural land factor share + three-tier education labor |
| `hh_quintile.py` | Urban/rural × quintile, 10 households (income yearbook + Engel consumption approximation) |
| `fof.py` | Flow-of-funds institutional transfers + urban/rural income-source composition |
| `census_emp.py` | Census employment structure by industry + rural share |
| `xlscrypt.py` | Encrypted-Excel yearbook decryption reader |
| **`sam4.py`** | **v4 SAM main assembly (155 accounts) + balance check + multiplier + CSV export** |
| `sam4_agsplit.py` | Agricultural crop split (→177 accounts) |
| `impact_sam4.py` | CASM scenario → SAM impact assessment |
| `sam.py` | v3 comparison SAM (211-sector competitive IO) |

**Reproduction commands**:

```bash
cd /root/data/CASM/io_impact
python3 sut.py            # foundation self-check
python3 sam4.py           # build v4 SAM, export output/CHN_AFS_SAM_2023.csv
python3 sam4_agsplit.py   # agricultural crop split, verify 177-account balance
python3 impact_sam4.py output/casm_runs.pkl 2035   # CASM scenario impact assessment
```

**Output**: `output/CHN_AFS_SAM_2023.csv` (IFPRI format: account×account + total row/column).

---

*This report corresponds to the Chinese version `SAM_technical_report_zh.md`.*
