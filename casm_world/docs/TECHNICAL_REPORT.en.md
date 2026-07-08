# CASM-World Global Agricultural Partial-Equilibrium Joint Model — Technical Report (casm_world)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/casm_world/` · **Repo**: `git@github.com:xinru-han/casm_py.git` (main, commit ffb17d4)

---

## 1. Background and Objective

The CASM Python port is a **single-region (China)** agricultural partial-equilibrium model: given world prices as exogenous inputs, it solves China's domestic equilibrium for 15 crops/livestock products. That suffices for purely domestic scenarios, but the moment you ask a **two-way spillover** question — "how does a rise in Chinese soybean demand transmit to planting area in Brazil/USA, and then feed back into the import price China pays?" — the single-region model is helpless: world prices are pinned, China is a price-taker, and the feedback loop is severed at the border.

> **CASM-World's objective: embed China (CASM) inside a multi-region world agricultural model so that world prices are endogenous, and China's production/consumption/trade shocks transmit through the world market to other countries and feed back into China.**

Implementation (confirmed with the user): rather than rewriting a world model, we adopt USDA ERS's **PEATSim** (Partial Equilibrium Agricultural Trade Simulation) as the world skeleton and replace **the China region's data** with CASM's authoritative balance sheets. Thus:

- **Model structure/equations = PEATSim** (constant-elasticity + partial adjustment; net-trade closure; world-price clearing);
- **China data = CASM balance sheets** (0DATA.XLSX 2022/2023 columns);
- data for the other 12 regions, behavioural elasticities, macro, and tariffs all come from updated PEATSim/SILK-family workbooks.

Pure Python (only `numpy`), base year **2023** (latest complete FAO/PSD year), projection **2024–2035**, ~**1 min** runtime. The codebase is adapted from the **SILK Python port** — PEATSim is SILK's ancestor with the same equation and parameter structure, so the `cw/` layers map one-to-one onto the SILK port.

---

## 2. Design and Data Rules

| Component | Source |
|---|---|
| Model structure/equations | **PEATSim** (constant-elasticity + partial adjustment; net-trade closure; world-price clearing) |
| Regions | PEATSim's 12 regions + ROW: US / EU / Japan / Canada / Mexico / Brazil / Argentina / **China** / Australia / NZ / Korea / India + rest-of-world |
| Commodities | **31** (grains, oilseeds / oil / meal, sugar, cotton, meat, milk & dairy, biofuels) |
| **China data** | **CASM balance sheets** (0DATA.XLSX 2022/2023 columns, authoritative) |
| Other-country data | World workbook `0model_update20250315.xlsx` (USDA-PSD basis, 2022/2023 — same vintage as the latest FAO data; Japan, missing from FAO SUA, is filled here) |
| Behavioural params (elasticities) | **PEATSim `params.xls`** (full 13-region elasticity system) |
| World prices (base) | **2023 actual prices** (PEATSim's own `BASPRICE` is a pre-2010 extrapolation — e.g. 2023 rice 321 vs actual 500 USD/t — overlaid with the updated price table; elasticities stay PEATSim's) |
| Macro (GDP / pop / exch) | Updated `Macrodata_update20250315.xlsx` (to 2035; PEATSim's own stops at 2017) |
| Tariffs | Updated `TariffCuts.xlsx` (incl. 2025 current policy) |
| FAO data | SUA / QCL / FBS bulk data downloaded (`/root/data/CASM/fao_data/`) for cross-checking |

**Region set** (`cw/data.py:REGIONS`): `usa e15 jpn can mex brz arg chn aus nzl kor ind + row`. The world workbook holds 11 further named minor regions (rus ukr tha egy idn irn mys vnm tur phl + its own row), all **folded into ROW** (`ROW_MEMBERS`) at assembly, so CASM-World's ROW is "the whole world minus the 12 named regions".

**Commodity set** (`cw/data.py:_sets`): 31, ordered `ric whe crn ocg | sbs sbo sbm nbs nbo nbm rbs rbo rbm | ddg eth bdi oto | ctn sug sca sbe | bfv prk plm mlk but che ndm fmk wdm oda` — i.e. grains, the three "seed–oil–meal" complexes (soy/sunflower/rapeseed), biofuels + other oil, cotton/sugar/cane/beet, and meat/milk/dairy.

**Units**: the whole model uses million tonnes / million hectares. CASM's 万 t / 万 ha are divided by 100; the world workbook's thousand tonnes by 1000.

---

## 3. China-Data Rule: CASM Coverage + Reverse ROW Absorption

This is CASM-World's **core departure** from plain PEATSim (`cw/data.py:_china_override`), and the user's hard rule:

**(1) China's production, consumption, and trade of each commodity all use CASM data.** `CASM_MAP` maps CASM commodities to PEATSim commodities (with caliber conversion); `CASM_QMAP` writes CASM's production QX0 / imports QM0 / exports QE0 / food QDF0 / feed QDL0 / crush QDC0 / area AC0 into the China column item by item; CASM's seed QDS0 / loss QDW0 / other QDO0 / processing QDP0 are folded into "other use" (`CASM_OTH`).

**(2) When CASM disagrees with the world workbook, the production difference is absorbed in reverse by ROW** (world total preserved): for production/area, `ROW = max(ROW − (CASM_new − world_old), 0)`. So after swapping China to CASM caliber, the world's production/area totals match the published figures **to the last digit** — whatever China gains is clawed back from ROW.

**(3) The trade difference passes into ROW via the world rebalancing mechanism, and ROW's "other use" closes the account as residual.** China's trade difference is not netted out here item by item; it is left to the **world-trade rebalance** in `_base_process`: compute the global net-export error `werr = ΣEXP − ΣIMP`, add it to ROW's imports, distribute it across ROW's existing food/feed/other/crush/fuel structure in proportion, and let ROW's "other use" absorb the residual so ROW's account closes.

**(4) Commodities CASM does not cover keep the world workbook for China**: the sunflower complex (nbs/nbo/nbm), dairy sub-splits (but/che/ndm/fmk/wdm/oda), biofuels (eth/bdi/ddg), and other oil (oto) — CASM does not track these, so the China column keeps its PSD values.

**Identified and handled caliber differences**:

| Commodity | Caliber conflict | Handling |
|---|---|---|
| Rice | CASM records paddy; PEATSim records milled | **×0.70 → milled** (matches PSD, same-source verified) |
| Sugar | CASM sugar-equivalent ≈8 Mt vs PEATSim cane-raw ≈105 Mt | **Not mapped** (`SUGC/SUGB` keep the world workbook; a 13× gap would contaminate the world sugar market) |
| Raw milk | CASM records dairy imports in raw-milk equivalent and books consumption as food; in PEATSim raw milk is non-tradable and consumption clears through processing (PROCEQ) | **Not mapped** (both productions are same-source consistent at 41.97 Mt; mapping would only break the processing closure) |
| China seed/loss/processing demand | CASM lists these separately; PEATSim has no counterpart | Folded into "other use" |

**The lag year (2022) account is NOT closed**: the lag year enters only as the lag of the dynamic equations and does not itself participate in the equilibrium solve; its **ending stock must stay equal to the base-year opening stock** (workbook consistency). So for the lag year `_china_override` only recomputes China's consumption total and **does no ROW residual closure**; only the base year closes the account (China ending stock = opening + prd + imp − exp − con, ROW "other use" absorbs the China revision).

---

## 4. Modules

| File | Content |
|---|---|
| `cw/gdxxrw.py` + `cw/xls_reader.py` | Excel / BIFF8 reading (pure Python, bundled legacy .xls reader, no xlrd / GAMS gdxxrw needed) |
| `cw/data.py` | Data layer: 13-region RAWDATA assembly · **CASM China coverage + ROW absorption** · account closure · world-trade rebalance |
| `cw/calib.py` | Price block, PEATSim elasticities (partial-adjustment scaling), trade partition (exp2/expz/imp2/impz), intercept calibration |
| `cw/model.py` | Reduced MCP: world price PRF ⊥ global export = import; Newton solve |
| `cw/simulate.py` | 2024–2035 recursive dynamics (per-year macro/tariff/lag update, world-price solve) |
| `run_baseline.py` | Top-level entry: run baseline → long-table CSV + benchmark check |

**4.1 Data layer `cw/data.py`** — see §3. Produces `q0` (base-year nI×nR matrices per variable), `NET0` (base net exports), and `china_diff` (China-vs-world-workbook per-item adjustments, for auditing).

**4.2 Calibration layer `cw/calib.py`** — assembles PEATSim's price-block parameters (tariff wedges, transport, processing/feed price spread FEEDPRFAC, target-price wedge TW, TRQ second-tier tariff Tm2/Z0) and behavioural elasticities (area `yahela`, yield `yldela`, livestock `metelap`, crush `oilela`, food `fodela` + GDP elasticity, feed `fedela`, dairy `daielap`, stocks `ESTELA`, import/export `impela/expela`), applying **partial-adjustment scaling** (lag terms `LAM_*`). The trade partition assigns each (commodity, region) to one of exp2 / expz / imp2 / impz, deciding which side (import or export) is behavioural and which is residual. Base-year world prices `PRF0` are set from 2023 actual prices.

**4.3 Model layer `cw/model.py`** — the reduced MCP (see §5). Contains the full behavioural block: crop area × yield, livestock (with a feed-cost term feCost), oilseed crush → oil/meal, dairy (proportional to raw-milk production), food demand (price × per-capita GDP), feed demand, other use (scaled by total tracked use), and stocks (`EST(t)=EST(t-1)·(PRFC ratio)^ESTELA`). **Intercept calibration** (`_calibrate_intercepts`) makes base prices + lags reproduce every base-year quantity exactly.

**4.4 Dynamic layer `cw/simulate.py`** — recursive: `set_year` swaps macro/exchange/tariffs, the previous year's production/yield/crush/consumption/stock become this year's lags, `solve_world` back-solves this year's world prices, rolling to 2035.

---

## 5. Solution Method

The **reduction strategy** is identical to the SILK port: the only globally-coupled unknowns of the entire world model are **the world prices PRF of the traded commodities** (~26).

Given a set of world prices PRF:

1. **Price block, forward** (`_prices`): each region's import parity `PIM=(1+tariff+TRQ)·PRFC+transport`, export price `PEX=PRFC`, domestic price `PDOM=θ·PEX+(1−θ)·PIM` (trade shares θ fixed at base), consumer price `PCN`, feed price `PFE`, producer price `PPR=PDOM+target-price wedge`;
2. **Supply/demand, forward** (`_quantities`): each region's area/yield/production, livestock, crush, dairy, food/feed/other/stock all follow in closed form from the price block;
3. **Net trade and gross closure** (`_trade`): net export `NET=PRD+opening stock−consumption−ending stock`, split into gross EXP and gross IMP by the exp2/expz/imp2/impz partition;
4. **World-clearing residual**: `excess(i)=Σ_r EXP(i,r) − Σ_r IMP(i,r)`.

The world market-clearing condition

$$
\sum_r EXP(i,r) = \sum_r IMP(i,r) \quad \perp \quad PRF(i), \qquad \forall\ \text{traded commodity } i
$$

forms a **square system** (26 equations, 26 PRF), solved by **Newton iteration** (`solve_world`): numerical Jacobian (forward difference), `np.linalg.solve` for the step, step-length damping (per-step relative change ≤50%), price floor 1e-6. Fischer–Burmeister complementarity is only needed where a gross-flow non-negativity bound binds; near the benchmark all bounds are slack, so plain Newton converges.

**Why this reduction works**: given world prices, each region's price block, supply/demand, and net trade are all **forward-computable** closed-form functions with no other global coupling — the only thing tying the regions together is "global exports must equal global imports". So the tens of thousands of region-level equations collapse to a solve over just ~26 world prices — precisely the generalisation to the world level of the CASM Python port's "the unknowns are only PX" idea.

---

## 6. Validation

**2023 benchmark reproduction** (`model.benchmark` / `run_baseline.py`): forward-solve at base world prices `PRF0` + lags, compared item-by-item to base data —

| Metric | Max abs deviation |
|---|---|
| Production PRD | ~1e-13 (machine precision) |
| Consumption CON | ~1e-13 |
| Area AREA | ~1e-13 |
| Imports IMP | ~1e-13 |
| Exports EXP | ~1e-13 |
| World clearing excess | ~1e-13 |

**World trade balance**: after ROW rebalancing, the global export−import residual across all 31 commodities is **7e-15**.

**Recursive projection 2024–2035**: every year converges, world clearing ~1e-13, **3–4 Newton iterations** per year.

**China trajectory (CASM caliber, 2023→2035)**:

| Variable | 2023 | 2035 |
|---|---|---|
| Soybean imports | 98 Mt | 106 Mt |
| Corn imports | 27 Mt | 37 Mt |
| Wheat imports | 12 Mt | 21 Mt |
| Pork production | 58 Mt | 70 Mt |

Directions and magnitudes match the single-region CASM and the USDA/OECD outlooks, and these import increments now transmit through world prices onto exporters' planting decisions.

---

## 7. To Refine (Before Policy Simulations)

The current version reaches a **reproducible-baseline, year-by-year-convergent** state, but before formal policy simulations the following are held at simplified settings and need to be activated/refined first:

- **Biofuel / sugar / OTO / DDG production held at base** (`PRD0`, not price-responsive); fuel demand `FUE` is likewise held at base. A biofuel/sugar policy needs its price-response block wired in.
- **Feed demand uses own-price elasticity** (`fedela_own`, only the diagonal feed=feedj term), without the full cross-substitution terms; fine feed-substitution scenarios need the full cross matrix expanded.
- **Target-price wedge TW and TRQ-quota complementarity inactive** (baseline runs unconstrained); US/China target-price or TRQ policies need the complementarity conditions activated.
- **The China module currently uses CASM data + PEATSim China elasticities**: China's *data* come from CASM, but China's *behavioural equations* (area/yield/demand responses) are still PEATSim's China elasticities. If China's behaviour should be **fully governed by CASM equations** (CASM's own supply/demand functions and policy closures), do a **CASM ↔ world-price iterative coupling** like the beef-simulation interface: the world model clears to world prices → feed them to CASM to solve China's equilibrium → China's net trade goes back to the world model → iterate to consistency. This architecture is reserved — and **is exactly what the later `casm_prov/prov_world.py` (provincial CASM ↔ world) actually implemented**.

---

## 8. File Manifest

| File | Content |
|---|---|
| `README.md` | Model overview, design-rules table, run instructions, validation summary |
| `run_baseline.py` | Top-level entry: run the 2024–2035 baseline, output CSV + benchmark check |
| `cw/__init__.py` | Package marker (empty) |
| `cw/gdxxrw.py` | GAMS-gdxxrw-style symbol loading (`load_symbols`, Index-page-driven multi-table read) |
| `cw/xls_reader.py` | Pure-Python BIFF8/.xls reader (no xlrd dependency) |
| `cw/data.py` | Data layer: 13-region RAWDATA assembly · **CASM China coverage + reverse ROW absorption** · account closure · world-trade rebalance |
| `cw/calib.py` | Calibration layer: price-block parameters · PEATSim elasticities (partial-adjustment scaling) · trade partition · base-year world prices |
| `cw/model.py` | Model layer: full behavioural block · intercept calibration · reduced MCP (PRF ⊥ global clearing) · Newton solve · benchmark check |
| `cw/simulate.py` | Dynamic layer: 2024–2035 recursion (per-year macro/tariff/lag → world-price solve) |
| `docs/TECHNICAL_REPORT.zh.md` / `.en.md` | This technical report (Chinese / English) |

**Outputs** (`output/`, generated at run time):
- `casm_world_results_long.csv` — long table (commodity / region / year / variable / value);
- `casm_world_benchmark.txt` — 2023 benchmark reproduction check.

**Run**:

```bash
python3 run_baseline.py     # baseline 2024–2035 (~1 min), output CSV + benchmark check
python3 -m cw.data          # data layer only: world balance & China coverage check (prints China base + largest adjustments)
```

Dependency: `numpy`. No GAMS / xlrd needed (bundled pure-Python legacy .xls reader).

**Related modules**: `base/` (CASM Python single-region China baseline) · `casm_prov/` (provincial CASM, whose `prov_world.py` implements the provincial CASM ↔ world-price iterative coupling described in §7 above) · upstream lineage: USDA ERS PEATSim → SILK → SILK Python port → this model.
