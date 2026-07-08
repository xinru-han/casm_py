# CASM Economic-Impact Assessment Module — Technical Report (io_impact: IO / AFS / SAM)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/io_impact/` · **Repo**: `git@github.com:xinru-han/casm_py.git` (main)

---

## 1. Background and Goal

CASM (agricultural partial equilibrium) answers only "how much agriculture produces and at what price": it delivers each commodity's output, consumption, trade, and price, but cannot answer the whole-economy questions that follow —

> **How much food-processing, catering, and transport output does an agricultural output/price change pull along? How many sector-level jobs does it create? How much more do urban vs rural households earn? How does a cost shock propagate downstream through prices?**

These are **inter-industry linkage** questions, whose standard tools are input-output multiplier analysis (Leontief) and SAM multiplier analysis. This module bolts a **one-way, downstream** economic-impact layer onto CASM / CASM-World: CASM handles the agricultural equilibrium, and this module takes its agricultural results as an exogenous shock, propagates them across the whole-economy 211-sector table, and outputs **sector output/GDP, sector employment, urban-rural household income, and downstream price transmission**.

**Positioning (important)**: **no simultaneity, no feedback, pure post-processing**. CASM's output-price pair is the joint result of a single equilibrium; this module performs only an accounting-sense "pull-along / correspondence" decomposition, not a new general equilibrium. Base year **2023**, aligned with CASM-World. The work spans three model layers: a quantity model (volume propagation `ΔX = L·Δf`), a price model (cost-push `Δp = (I−A^T)^{-1}·Δv̄`), and Type I / Type II & SAM multipliers (with the income-consumption induced loop, giving the full urban-rural income effect).

---

## 2. Two-Layer IO Structure (A: 211 sectors, B: commodity-level)

The module builds two assessable IO system layers sharing one Leontief / satellite / SAM / AFS engine (`impact._layer`):

### A-layer: official 211-sector domesticized table

- Data source `/root/data/数据/2023投入产出表/`: **b01** = 2023 national 211-product-sector × 211 competitive-import table (with 6 disaggregated agri sectors: grain 01001, other-agri 01002, forestry 02003, poultry 03004, livestock & other animal 03005, aquaculture 04006; value-added block = labour compensation / net production tax / depreciation / operating surplus; final-use columns = rural households FU101 / urban households FU102 / government FU103 / capital formation FU201 / stock change FU202 / exports EX / imports).
- **Domesticization** (`io_data.domesticize`): a competitive-import table counts imports as intermediate inputs, overstating domestic multipliers. Imports are removed proportionally to yield a "domestic-goods" IO table. Import removal supports **commodity-level directed allocation** (`build_import_alloc`) — imported soybean is directed by use (crushing → processing sector, feed → feed processing, food → urban/rural household consumption) rather than smeared uniformly.
- **Calibration** (`calib.py`): a 211→42-sector mapping (GB/T 4754 two-digit codes) is built; aggregate gross output is matched sector-by-sector against the official non-competitive **b04** (42 sectors, imports separated); the "proportional removal" approximation is then checked against b04's true domestic multipliers. Result: aggregate GO matches (1e-15), and domestic Type I output-multiplier deviation is within **±4%**.

### B-layer: commodity-split table (221 sectors)

The A-layer's agriculture has only 6 broad sectors and cannot connect to CASM's commodity dimension. The B-layer (`disagg.split_table`) splits the two agri sectors:

- grain → rice / wheat / maize / other-grain;
- other-agri → soy / oil-crop / cotton / sugar / potato / vegetable / fruit / residual.

Split mechanism:

- **Column split** (each commodity's input structure): injected by commodity cost-intensity. The cost-benefit panel (2023, per-commodity, `costdata.build_cost_shares`) gives each commodity's fertiliser/pesticide/machinery input intensity, differentiating the parent sector's input column by commodity.
- **Row split** (which sectors use each commodity as an input): **directed allocation** by CASM use-structure (food → household consumption, feed → feed processing, processing → the matching processing sector), then **RAS** to reconcile rows and columns.
- **Conservation**: after the split, aggregation reproduces the parent sector exactly (1e-17); whole-table row/column balance is 5e-11.

Assessment defaults to the B-layer (commodity-level, whose shock caliber best matches CASM); the A-layer is kept for 211-sector cross-checks and quick assessment.

---

## 3. Double-Counting-Safe Dual Channels (core caliber)

CASM's output/consumption/trade/price are the **joint result of a single equilibrium**. Treating them as separate exogenous shocks and adding them would double-count severely. The module hard-constrains the interface into **two separate, non-additive channels**:

### Channel 1: quantity shock (final-demand caliber)

Only the **components** of the final-demand identity are taken as the shock; feed/processing/seed/loss are all treated as intermediate uses (propagated automatically by Leontief, **not** entering Δf):

```
Δf = (Δfood + Δexport + Δstock − Δimport) × base_price
ΔX = L · Δf   →  ΔVA = v·ΔX (sector GDP),  ΔL = e·ΔX (sector employment)
```

`Bridge.demand_shock` builds Δf commodity by commodity; feed demand enters as an intermediate input to the feed-processing sector and propagates through the Leontief inverse across the whole chain — it **never** re-enters final demand.

### Channel 2: price shock (cost-push caliber)

```
Δp = (I − A^T)^{-1} · Δv̄     (domestic-goods price exogenous + imported-intermediate cost shock)
```

- **CASM equilibrium-price pinning strategy**: CASM's domestic equilibrium price is pinned exogenously **only when it moves materially (|Δp/p| > 0.1%)**; area-type scenarios usually don't move prices (CASM prices are anchored by the world price), so the price channel should instead be triggered/validated via **PWMGR0 world-price scenarios**.
- **Import-price channel** (`Bridge.import_cost_shock`) is constructed **first-principles** from CASM's use-structure: crushing/processing imports → the matching processing sector's cost, feed imports → feed processing, food imports → a direct urban-rural cost-of-living effect. It deliberately **does not** route through Z_imp import-row attribution — the same parent commodity would cross-contaminate across sub-commodities.
- **Margin-squeeze indicator**: a sector clamped by import parity (e.g. soybean-oil crushing) has its output price pinned to the CASM equilibrium while its cost rises; its cost transmission has nowhere to go, so the module outputs a **unit-margin change** (margin squeeze) instead of a spurious price passthrough. Demo: imported soybean price +101% → crush margin −45 percentage points.

> The report layer presents the two channels **side by side**, explicitly flagged "not additive". The quantity channel answers "how much economic activity/employment does agriculture **producing more** pull along"; the price channel answers "how does an agricultural/input **price/cost change** propagate down the chain".

---

## 4. SAM Construction (v4: IFPRI-standard 155 / 177 accounts)

On top of the two-layer IO, the module builds a China agri-food Social Accounting Matrix benchmarked against IFPRI (Vietnam 2023 SAM, 109 accounts), used for distributional impact and full-loop multipliers. The SAM evolved over four versions; v4 is the complete one.

### One key design: LAB must split into urban/rural

The base SAM in `sam.py` established a hard rule: **the labour factor account must split into LAB_U / LAB_R (two factor accounts)**. A single pooled LAB misallocates agricultural income to urban households (agricultural labour compensation accrues overwhelmingly to rural). The urban-rural split is in §5. Where the original data lacked a flow-of-funds table, inter-institutional transfers close via a **disposable-income total residual** (enterprise/government → household net transfers and household direct tax), explicitly flagged as an approximation.

### v3 (`fof.py`): real institutional-block flows

Introduces the Statistical Yearbook 2024 non-financial flow-of-funds (2022, GDP-scaled to 2023) + urban/rural income-source composition, turning the institutional block's property income / direct tax / social security / transfers into real flows, superseding v2's residual closure.

### v4 (`sam4.py`): IFPRI-standard 155 accounts, complete

**155 accounts** = 60 activities (a-) + 70 commodities (c-) + trc (trade-transport margins) + 5 factors (flab-l/m/h three skill tiers + flnd land + fcap capital) + 10 households (urban-rural × quintile) + ent + gov + 4 tax accounts (stax product tax / mtax tariff / atax net production tax / dtax direct tax) + s-i + dstk + row.

| Data block | Source |
|---|---|
| Activity×commodity / margins / product tax | b02 supply + b03 use tables (`sut.py`, official Margins / TP columns) |
| Tax by industry & type | Tax Yearbook 2024 table 1-3 (`taxes.py`, reconciled to Fiscal Yearbook totals) |
| Tariff / export rebate | Fiscal Yearbook 2024 |
| Quintile income | Household Survey Yearbook 2024 tables 1-2-4 / 1-3-4 (`hh_quintile.py`) |
| Quintile consumption | Provincial Engel-curve approximation (no such yearbook table; flagged) |
| Three-tier education labour | **Official caliber**: Labour Statistics Yearbook 2024 table 1-38 (`factors.YB138`, MinerU OCR + manual transcription; finance/education high-tier 80% / 78%, agriculture low-tier 93%) |
| Land factor | Cost-benefit compendium land-rent share (1.96 trillion), split out of agriculture's labour+capital |
| Institutional transfers | FOF non-financial 2022 + income-source composition 2023 (same as v3) |
| Encrypted-yearbook reading | `xlscrypt.py` (Excel default password VelvetSweatshop, msoffcrypto) |

Accounting convention (IFPRI): commodity rows collect from all users at purchaser prices; commodity columns pay domestic activities (basic-price make) + imports (row) + product tax (tariff removed) + tariff + margins. Savings is the institutional residual → s-i, giving **all-account row/column balance (1e-14)**. Exports `output/CHN_AFS_SAM_2023.csv` (IFPRI format).

### Commodity split (`sam4_agsplit.py`): 177 accounts

Reusing the disagg machinery, a-agriculture / c-agri-products are each split into 12 commodities (155 → **177 accounts**): imports by commodity (**soybean import 83%!**), feed/processing/food directed + RAS, differentiated per-commodity land intensity; the full SAM still balances at 1e-14.

---

## 5. Employment & Urban-Rural Satellite

The IO table has only "labour compensation (10k yuan)", not "number of employed". Sector employment output requires an employment satellite; urban-rural income requires splitting labour compensation urban/rural. Both are upgraded to v2 official caliber.

### Employment satellite (v2, `census_emp.py`)

- **Structure** from the **2020 Census Yearbook table 4-5** (B0405 national / a city / b town / c rural), by industry **major class** (96 classes, GB two-digit codes, long-form 10% sample);
- **Level** anchored by **2023 official three-sector employment** (primary 16882 / secondary 21520 / tertiary 35639 万persons, CME series); within each class, allocated to the 211 sectors by labour compensation. The total reproduces **74041 万persons** exactly.
- **Class merging**: census classes 92/93/96/12 merge into b01 prefixes 91/95/11 (the IO table folds these into neighbouring sectors).

### Urban-rural split (v2)

Principle: **census sets structure, income side sets level**.

- **Agriculture**: split directly by census resident share — rural share ≈ **81%**; the λ relative-wage coefficient is **not applied to agriculture** (operating income has no urban-rural wage gap);
- **Non-agriculture**: a rural relative-wage coefficient **λ** is introduced, bisection-calibrated to the rural households' total wage income (from income-source composition);
- Society-wide rural labour-compensation share ≈ **16.9%**.

The three skill tiers (`factors.py`) use official caliber (Labour Statistics Yearbook 2024 table 1-38); absent the official table, it falls back to an indirect "census urban-rural education distribution ⊗ industry urban-rural composition" approximation (flagged as a weak approximation).

---

## 6. CASM Shock-Injection Pipeline

Two assessment pipelines share the same shock caliber (§3 double-counting-safe); they differ in the injection target.

### A/B-layer IO pipeline (`impact.py`)

`run_casm_scenario.py` runs CASM baseline + scenario to a pickle → `impact.py` reads the pkl, `Bridge.scenario_from_sheets` extracts the target-year supply-demand balance → `build_system` builds the A/B layers → `assess` produces all dual-channel metrics → `report_md` emits markdown + `_sectors.csv` detail.

**CASM output adaptation (engineering notes)**:

- CASM output-table columns start at **2024** (no 2023 column); the B-layer structural weights use the earliest available year (the 2023↔2024 structural difference is negligible);
- food quantity is taken from the `TOTAL FOOD DEMAND BY ALL HOUSEHOLD` row;
- prices are in the `PRICX` table (yuan/tonne);
- area-type scenarios **do not move prices** (CASM prices are anchored by the world price); the price channel must be validated by `PWMGR0` world-price scenarios.

### v4 SAM pipeline (`impact_sam4.py`)

`build` assembles the 177-account commodity-level SAM and computes the endogenous multiplier matrix `M` (endogenous: activities + commodities + trc + factors + households + ent; exogenous: gov / tax-to-gov / s-i / dstk / row) → `shock_vector` builds the shock via the identity `Δf=(ΔQDF+ΔQE+ΔSTV−ΔQM)×base_price` → `dy = M @ z` → outputs activity output, three-tier labour / land factor income, ten-household income, and government tax (endogenous tax base).

**Key**: the Δf identity already nets out imports (domestic-absorption caliber), so it is **injected into domestic activity accounts (a-commodity / a-processing), not commodity accounts** — injecting into c-commodity accounts would, via their fixed import share, wrongly leak import-substitution-scenario demand abroad. The induced round still uses the average import share. Usage: `python3 impact_sam4.py <pkl> <year>`.

---

## 7. Validation

| Step | Check | Result |
|---|---|---|
| `io_data` | b01/b04 row/column balance | 1e-15 |
| `calib` | 211→42 aggregate GO vs official b04 | matches 1e-15 |
| `calib` | proportional-removal approx vs official non-competitive multiplier | within ±4% |
| `leontief` | L·f reproduces gross output / price model reproduces p=1 | 1e-15 |
| `disagg` (B-layer) | aggregation reproduces parent / whole-table balance | 1e-17 / 5e-11 |
| `afs` | AFS-GDP share (sector/attribution dual caliber) | 13.1% / 10.6%, in the literature range |
| `satellite` | employment total reproduction | 74041 万persons |
| `sam.py` | all-account row/column balance | 1e-15 |
| `sam4.py` | all-account row/column balance (155/177) | 1e-14 |
| demo | imported soybean price +101% → crush margin | −45 pp (margin squeeze) |

---

## 8. Usage

```bash
# 1. Run CASM baseline + scenario to a pickle (slow; run in background)
python3 run_casm_scenario.py            # edit growth_overrides in the script to define the scenario
python3 run_casm_price_scenario.py      # price channel: PWMGR0 world-price scenario

# 2a. IO assessment (default B-layer commodity-level, year 2030)
python3 impact.py 2030 B                # or 2035 A
# output: output/impact_<tag>_<year>_<layer>.md + _sectors.csv

# 2b. v4 commodity-level SAM assessment (activity/factor/ten-household distribution)
python3 impact_sam4.py output/casm_runs.pkl 2035
# output: output/impact_v4sam_<year>.md

# 3. Build and validate the SAM standalone
python3 sam4.py                         # 155 accounts, prints all-account balance
```

Programmatic interface:

```python
from impact import build_system, assess, report_md
from bridge import Bridge
# casm_base: 2023 balance-table dict (extracted from CASM output by Bridge.scenario_from_sheets)
sys_ = build_system(casm_base=base_struct)
res  = assess(sys_['B'], base_bal, scen_bal, imp_dp={'SOYS': 1.01})  # import-price channel
md   = report_md(res, sys_['B'], 'scenario', 2030)
```

**Output-commit note**: the repo `.gitignore` excludes `output/`, so artifacts like the SAM csv need `git add -f output/CHN_AFS_SAM_2023.csv` to be committed.

**Encrypted-yearbook reading**: most statistical-yearbook xls files are encrypted with Excel's default password; `xlscrypt.py` decrypts with `VelvetSweatshop` via msoffcrypto and reads transparently to callers.

---

## 9. Limitations

- **Fixed coefficients, no factor constraints**: the A matrix is a 2023 snapshot; wages/factor prices are not endogenous to supply-demand. Results are accounting-sense "pull-along / correspondence", not a general equilibrium; suitable for marginal-to-moderate scenarios, with RAS coefficient updates or cautious interpretation for the long run.
- **Quantity and price channels are not additive**: two facets of one equilibrium, presented side by side.
- **Fine-sector employment is estimated**: employment statistics reach only ~19 divisions / 96 major classes; the 211 fine sectors are allocated by labour compensation and are estimates; division-level aggregates are more reliable. Agricultural employment includes much self-employment/part-time and has a special caliber.
- **Urban-rural split uses the resident caliber**: migrant-worker cross-sector flow and informal employment are not modelled.
- **Several SAM approximations**: quintile consumption is Engel-inferred (no yearbook table); institutional transfers use residual closure absent FOF (v4 improves this with real FOF flows); the education three-tier indirect method absent the official table is a weak approximation (v4 upgraded to the official Labour Statistics Yearbook caliber).
- **Price-channel trigger condition**: area-type scenarios don't move prices and must be driven by world-price (PWMGR0) scenarios; sectors clamped by import parity are shown as a margin-squeeze indicator, not price passthrough.
- **Import removal is proportional**: calibrated against the official 42-sector non-competitive table (multiplier deviation <±4%).

---

## 10. File Manifest

**Core engine & data layer**

| File | Content |
|---|---|
| `io_data.py` | Read b01 (211 competitive) / b04 (42 non-competitive), proportional import removal → domestic table; balance 1e-15 |
| `calib.py` | 211→42 aggregation & dual-scale calibration to the official non-competitive table (GO matches, multiplier deviation within ±4%) |
| `leontief.py` | Leontief inverse, Type I/II, price model, hypothetical extraction, forward/backward linkage |
| `disagg.py` | **B-layer** commodity split (columns by cost-intensity, rows by CASM-use directed + RAS, conservation 1e-17) |
| `costdata.py` | Cost-benefit panel (2023) → commodity input intensity (fertiliser/pesticide/machinery) |
| `afs.py` | Agri-food system accounts: AFS-GDP (sector/attribution dual caliber), hypothetical extraction, block-flow table |
| `satellite.py` | Employment satellite, urban-rural labour-compensation split, urban-rural two-household Type II |
| `bridge.py` | CASM↔IO mapping; **double-counting-safe** shock caliber; `import_cost_shock` import-price channel |

**SAM (v4)**

| File | Content |
|---|---|
| `sam.py` | Base SAM (LAB_U/LAB_R split + urban-rural two households) + SAM multiplier; balance 1e-15 |
| `fof.py` | v3: non-financial flow-of-funds + income-source composition → real institutional-block flows |
| `sam4.py` | **v4 complete** IFPRI-standard 155 accounts; all-account balance 1e-14; exports `CHN_AFS_SAM_2023.csv` |
| `sut.py` | b02 supply + b03 use tables → activity×commodity / margins / product tax |
| `taxes.py` | Tax Yearbook 2024 tax by industry & type |
| `hh_quintile.py` | Household Survey Yearbook 2024 quintile income |
| `factors.py` | Land factor (cost-benefit land-rent share) + three-tier education labour (Yearbook 1-38 official caliber) |
| `census_emp.py` | 2020 census by-industry-major-class employment structure + urban-rural structure (v2 employment & split basis) |
| `xlscrypt.py` | Encrypted-xls decrypt & read (default password VelvetSweatshop) |
| `sam4_agsplit.py` | v4 commodity split (177 accounts, imports by commodity; balance 1e-14) |

**Shock injection & scenarios**

| File | Content |
|---|---|
| `impact.py` | A/B-layer main pipeline + markdown/csv report (`python3 impact.py <year> <layer> [pkl]`) |
| `impact_sam4.py` | v4 commodity-level SAM shock injection (into activity accounts, prevents import leakage) |
| `run_casm_scenario.py` | Run CASM baseline + scenario to pickle (quantity channel) |
| `run_casm_price_scenario.py` | PWMGR0 world-price scenario (price channel) |
| `docs/README.md` · `docs/方案设计_经济影响评估模块.md` | Existing design & caliber docs |

**Related modules**: `base/` (CASM Python baseline) · `casm_world/` (China+world joint model, this module's base-year alignment target) · `grid/` (gridded land competition) · `tfp/` (TFP satellite) · `cge/` (China agri-food CGE)
