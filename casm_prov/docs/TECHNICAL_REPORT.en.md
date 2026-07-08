# Provincial CASM Regional-Equilibrium Module — Technical Report (casm_prov)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/casm_prov/` · **Repo**: `git@github.com:xinru-han/casm_py.git` (main)

---

## 1. Background and Objective

The CASM Python port is a **national single-region** agricultural market-equilibrium model: one national price per commodity, one set of national supply/demand behavioural equations, clearing national output, demand and net international trade. It answers "how much the country plants, eats and trades", but **says nothing spatial**:

> **Which province is a producer and which is a consumer, and how grain is shipped between them, all sit outside the model; nor can it capture how one national shock (price, income, population growth) lands differently across provinces.**

This module, `casm_prov`, pushes the national model down to the **31 provinces** *without modifying* the CASM-Python engine (it only imports / calls the `casm` package), building a **nationally-linked regional equilibrium**: the national price is still unique and endogenous, but output, demand and — critically — **interprovincial net shipment** are resolved at the province level.

**Three architecture choices** (2026-07, confirmed with the user):

1. **Nationally-linked regional equilibrium** (not per-province independent solves) — all provinces share one national price and clear jointly;
2. **Endogenous interprovincial net shipment** — each province's net inflow/outflow is the residual given the national price, auto-aggregating to the national net international-trade position;
3. **2023 as the provincial base year** — each province's behavioural equations are calibrated to its 2023 balance sheet, projecting 2026–2035.

Data come from `../各省平衡表/*.xlsx` (31-province 2015–2023 Chinese balance sheets); parameters (elasticities, growth rates) are taken uniformly from the national model.

---

## 2. Economics (v1 Single-Price Spatial Equilibrium)

**Law of one price.** The core of v1: the country is one unified market and a single price prevails.

- **Price**: one **national producer price** `px(c)` per commodity per year (v1 baseline). After the interprovincial-transport upgrade (§5), each province faces a **local price** `px` ± freight, but international trade still clears at the national hub price `px`.
- **Supply**: each province uses the **national behavioural equations** — supply = area × yield, with area/yield responding log-linearly (EAP) to price; food/feed/processing/crush demand responding to price, income, population — but the **intercepts are calibrated to that province's 2023 base** balance sheet. That is, "national behavioural slopes + own-province base levels".
- **International clearing**: one **national "pool"** aggregates all provinces and clears international imports/exports against **world prices**. This is exactly the national CASM's `TRADEEQ + import/export complementarity`, with national `QX, QDT` replaced by sums over provinces:

$$
QX_{\text{pool}}(px) = \sum_p QX_p(px), \qquad QDT_{\text{pool}}(px) = \sum_p QDT_p(px)
$$

- **Endogenous interprovincial net shipment.** Given the national price, each province's net shipment (net interprovincial inflow) is the **residual** of demand minus output:

$$
\text{net\_shipment}_p(c) = QDT_p(c) - QX_p(c) \quad (\text{+ = net inflow, − = net outflow})
$$

$$
\sum_p \text{net\_shipment}_p(c) = QM_{\text{pool}}(c) - QE_{\text{pool}}(c) = \text{pool net imports}(c)
$$

**What the identity means**: interprovincial shipment is not a free unknown to solve for but a **residual that falls out automatically once the national price is set** — each province's deficit/surplus, summed across provinces, equals exactly the national net international-trade position. So the **whole-year problem has the same unknowns and equations as the national model** (the national `Model` supplies the layout, masks and world-price block); only `forward` changes from "one national evaluation" to "sum of per-province evaluations". The solve reuses the national model's **Fischer–Burmeister semismooth-Newton** machinery (import/export complementarity written as FB equations).

**Unknown layout** (`prov_model.RegionalModel.residual`): free prices `px[iP]`, international imports `QM[iM]`, international exports `QE[iE]`. The price equation is national supply/demand balance `QX+QM−QE−QDT=0` (summed over provinces); imports/exports are written as FB complementarities (import quantity ⊥ import-parity gap, export quantity ⊥ export-parity gap).

---

## 3. Data and Caliber Correction

### 3.1 Balance-sheet reading (`prov_reader.py`)

Each provincial workbook has one Chinese sheet per commodity, columns 2015–2023 plus a hierarchical row layout:

```
Supply ├ output ├ sown area (kha) ├ yield
       ├ imports          (international)
       └ net inflow       (INTER-provincial inflow)
Demand ├ food/feed/processing/other
       ├ exports          (international)
       └ net outflow      (INTER-provincial outflow)
```

- Chinese sheet name → CASM code via `SHEET_MAP` (稻谷→RICE, 大豆→SOYS, 豆粕→SOYM …), with a `kind` (an oilseed's "processing" is booked as crush QDC, otherwise as processing QDP);
- row label → field via `ROW_MAP`, extracting the **2023 column**;
- the grain-summary sheet yields each province's `grain_share` (used to scale un-itemised commodities);
- native units: quantities in **10k tonnes**, area in **thousand-ha** (÷10 on read to match the national `0DATA`).

### 3.2 Caliber correction: national control total × provincial share (2026-07-08)

**This is the key to the module's correctness.** Stacking the raw absolute values from the provincial workbooks lets caliber inconsistencies badly distort national net trade (soybean imports once inflated to 178 Mt). The correction (`prov_data.build_province_data`):

> **The national CASM base is authoritative.** For every commodity and every balance component, the national CASM 2023 total is distributed across provinces by **that province's share observed in the workbooks**, so

$$
\sum_p (\text{base component})_p \equiv \text{national CASM component}\quad(\text{exactly})
$$

Provincial heterogeneity enters **entirely through the shares**; the national totals never drift. The share basis per component (`_SYM_BASIS`):

| National symbol | Share basis | National symbol | Share basis |
|---|---|---|---|
| `QX0` (output) | output | `QDF0` (food) | food |
| `AC0` (area) | area | `QDL0` (feed) | feed |
| `QM0` (imports) | imports | `QDO0` (other) | other |
| `QE0` (exports) | exports | `QDP0/QDC0` (processing/crush) | processing |
| `QDW0/STV0` (loss/stock) | output | `QDS0` (seed) | area |

- **Commodities the workbooks do not itemise** (barley/sorghum/potato/cotton/sugar crops/aggregate calibers) are scaled from the national block by the province's **normalised grain-output share** `grain_share` (a rough placeholder, to be refined); whenever a component has no provincial signal, the grain share is used too — in both cases the shares sum to 1, so national reproduction always holds.
- **Food split into 4 household types**: `QDF0` is split into 4 households `QDFH0[h]` by national household shares;
- **Province population** = national × (province/national ratio `theta_pop`), income kept national; model convention `POPX = Σ/2` (population input ×2 by convention).

**Effect**: soybean imports corrected from an inflated 178 Mt back to the real ~112 Mt; rice/wheat/maize/pork base output, demand and net trade match the national CASM exactly (`prov_data.py`'s `__main__` self-check prints a per-commodity `Σprovince vs national` comparison).

### 3.3 Seed/loss/stock set to 0 (avoid double-counting)

The provincial balance sheets **only itemise food/feed/processing/other** demand; seed/loss/stock are not separated. Distributing the national values of these three to provinces and adding them into `QDT` would double-count, inflate national demand, and spuriously turn the nation net-import. So **these three are set to 0 at province level** (excluded when `_recompute_base` rebuilds `QDT0` after share distribution). After removing this double-count, national rice ≈ net export ~855 (10k t), close to the real self-sufficient pattern.

---

## 4. Modules

| File | Role |
|---|---|
| `prov_reader.py` | Reads the Chinese balance sheets → fields (output/area/import/export/food/feed/processing/other/domestic net-inflow·outflow); `SHEET_MAP` Chinese-commodity→CASM code; `ROW_MAP` row-label→field; takes the 2023 column; grain sheet gives `grain_share` |
| `prov_data.py` | `build_province_data(path,name)`: deep-copies the national `Data`, overwrites the base balance by **national control total × provincial share** (§3.2); splits food into 4 households; scales province population; wires the transport wedge (§5); `_recompute_base` rebuilds yield/per-capita/`QDT/QDTB/QBA1`; `__main__` self-checks national reproduction |
| `prov_model.py` | `RegionalModel`: reuses the national `Model`'s layout/masks/world-price block + FB semismooth Newton; `forward_agg` = sum of per-province forwards (each province at its local price `px+wedge`, the national trade block at the hub price `px`); `residual/solve_year` = one regional solve per year |
| `prov_simulate.py` | `run_regional()`: base year + 2026–2035 recursion; `_advance_yp` advances each province's `YearParams` by national growth rates (`casm.simulate.Growth`), one regional solve per year |
| `prov_output.py` | Result-table construction (province indicators, national summary, net-shipment matrices, all pandas DataFrames) |
| `run_prov.py` | Drives the v1 regional model: solves and writes Excel under `output/` |
| `transport.py` | Interprovincial freight table → price wedge (§5) |
| `prov_world.py` / `run_prov_world.py` | prov↔nation↔world three-level coupling (§6) |

**Key reuse**: both `prov_model` and `prov_data` call the `casm` package's `Data / Calibration / Model / YearParams / Growth` directly. The national solver is untouched — the provincial layer merely replaces "forward once" with "forward-and-sum", so all correctness of the national baseline is inherited automatically.

---

## 5. Interprovincial Transport and Price Wedge (transport.py, 2026-07-08)

The first step from v1's single national price to a **spatial price**: provinces no longer share one price but face

$$
\text{local\_price}(c,p) = \text{hub\_price}(c) + \text{sign} \cdot \text{freight}(c,p)
$$

- **Sign** (structural trade position): a structural net-importer province (`QDT>QX`) gets `sign=+1` (it pays freight to bring the good in, so local price > hub); a structural net-exporter gets `sign=−1` (it absorbs freight to ship out, so local price < hub).
- **Freight** = rate (yuan/tonne·km) × distance to the hub. The hub is Zhengzhou (the central national grain-logistics hub); distances are the road distances from each provincial capital to Zhengzhou in `DIST_KM`.
- **Rate**: bulk grain/oilseeds/meals/oils/sugar `0.15`; cold-chain/fresh (meat/eggs/milk/aquatic/vegetables/fruit) `0.5` (approximated from public road/water freight and cold-chain logistics reports — a single editable table for later refinement).
- **Cap**: `|wedge| ≤ 35% · hub_price` (a numerical + economic guard against local prices collapsing or exploding).

**Calibration and effect**: the wedge is baked into the province's base price `PX0`, so `Calibration` derives intercepts consistent with the local price, and **the base still reproduces national totals exactly** (no net change at the base year); in projection, province prices respond differentially, and transport friction slightly lowers trade — e.g. the soybean base equilibrium drops from the frictionless 112 Mt to 108 Mt, the friction effect. At the solver level, `forward_agg` evaluates each province at `px + wedge` while the national trade block stays at the hub price `px`.

---

## 6. Three-Level Coupling: prov ↔ nation ↔ world (fully endogenous prices)

`prov_world.py` + `run_prov_world.py` couple the provincial regional model with **CASM-World** (`../casm_world`, the PEATSim world block) so prices are **endogenous at all three levels**:

- the **world block** clears world prices `PRF(i)` (global net-trade balance);
- **China's national price** is set endogenously by the CASM regional model's import/export parity given the world prices;
- **each province** responds under the single national price.

### 6.1 Deviation linking

The linkage is anchored on **deviations from the common 2023 base year** — both models reproduce 2023 exactly, so no absolute-unit reconciliation is needed; only "change relative to the base" is transmitted:

```
world → China   PWM_c(t) = PWM0_c · PRF_i(t)/PRF_i(2023)      (replaces exogenous PWMGR0 growth)
China → world   China_NET_i = base_world_net_i + (reg_net_i(t) − reg_net_i(2023))
                (10k t/100 → Mt, rice paddy ×0.70; overwrites the world block's China
                 column, replacing PEATSim's China proxy)
```

- **world → China**: China's border world prices `PWM/PWE` are scaled by the world-price `PRF` ratio to the base (`_apply_world_prices`), replacing CASM's originally exogenous `PWMGR0` growth path;
- **China → world**: the CASM regional model's China net export (per linked commodity `factor·(QE−QM)/100`, rice converted by paddy 0.70) is injected as **base net trade + change relative to base** into the world block, overwriting the China column (`_WorldChina.forward` pins `v["NET"][i, chn]`). At the base year the change is zero, so the world block still clears exactly.

### 6.2 Damped Gauss–Seidel

Each projection year runs a **damped Gauss–Seidel** between the two solvers: (a) world prices → CASM, solve China + provinces; (b) China net trade → world, clear world prices; `PRF ← (1−damp)·PRF + damp·PRF_new`, until the relative change in linked world prices `< tol`.

**Soybean needs heavier damping**: soybean is the thinnest global bulk market and China is the dominant importer, so the new-value weight must be `damp ≤ 0.4` to stay stable — under-damping (e.g. 0.8) makes the soybean price spuriously spike / diverge.

### 6.3 Linkage exclusions

Sugar / biofuels are intentionally **not linked** to the world block (`EXCLUDE_LINK = {SUGA, SUGC, SUGB}`): PEATSim sugar/biofuel supply is held at base (inelastic), so its world price is unreliable, and the user excluded them.

**Run**:
```bash
PYTHONPATH=/root/data/CASM:/root/data/CASM/casm_python:/root/data/CASM/casm_world \
python3 -m casm_prov.run_prov_world      # ~20–40 min
```
Outputs under `output_world/`: `世界价格.xlsx` (endogenous world prices), `中国汇总.xlsx`, `净调运矩阵.xlsx`, `各省结果/`.

---

## 7. Validation

**v1 regional equilibrium**:
- all 11 years (base + 2026–2035) converge with `|F| ~ 1e-12` (~220 s);
- the identity `Σprovince net-shipment = pool net imports` holds **exactly**;
- direction is intuitive: Heilongjiang and Jilin are **net-outflow** (grain producers), Beijing and Hebei are **net-inflow**;
- national reproduction (`prov_data.py __main__`): rice/wheat/maize/pork base output, demand and net trade match the national CASM exactly; soybean imports corrected from an inflated 178 Mt back to ~112 Mt;
- after removing the seed/loss double-count, national rice ≈ net export ~855 (10k t), close to reality.

**Three-level coupling**: all 12 years (base + 2024–2035) converge, world `|excess| ~ 1e-11`; both models reproduce their own base year exactly (the linkage change is zero at the base, so the blocks do not perturb each other).

---

## 8. Usage and Outputs

### v1 regional model
```bash
cd /root/data/CASM
PYTHONPATH=/root/data/CASM python3 -m casm_prov.run_prov            # all 31 provinces (~4 min)
PYTHONPATH=/root/data/CASM python3 -m casm_prov.run_prov 黑龙江 吉林  # subset
```
Outputs (`casm_prov/output/`):

| File | Content |
|---|---|
| `全国汇总.xlsx` | National pool output/demand/net-import/prices |
| `净调运矩阵.xlsx` | Per-commodity province × year net-shipment matrix (last row ≈ national net imports) |
| `各省结果/<order>-<name>.xlsx` | Per-province output/area/yield/demand/**net shipment**/food/per-capita/feed/processing/crush/other |

### Three-level coupling
```bash
PYTHONPATH=/root/data/CASM:/root/data/CASM/casm_python:/root/data/CASM/casm_world \
python3 -m casm_prov.run_prov_world
```
Outputs (`casm_prov/output_world/`): `世界价格.xlsx`, `中国汇总.xlsx`, `净调运矩阵.xlsx`, `各省结果/`.

---

## 9. Limitations and Extensions

- **v1 single national price / international trade booked only at the pool level**: a true province-level price + bilateral flows (Takayama–Judge spatial price equilibrium) is the next step; the `transport.py` wedge is the first step toward it (upgrading the single price to a spatial one, though trade still clears at the hub price).
- **Provincial parameters are still taken uniformly from the national model** (elasticities, growth rates): province-specific parameter differentiation is to be added in `prov_data`.
- **Un-itemised commodities** (barley/sorghum/potato/cotton/sugar crops, etc.) are roughly scaled from the national block by grain-output share — a placeholder, to be refined.
- **The net-trade level of the world-block coupling** is still stabilised by the deviation method (transmitting changes only); absolute-level refinement is pending; the world block's other regional behaviour, tariffs, biofuels, etc. follow CASM-World as-is.
- Setting seed/loss/stock to 0 at province level is a conservative choice (to avoid double-counting); it can be relaxed once provinces can separate these three.

---

## 10. File Manifest

| File | Description |
|---|---|
| `prov_reader.py` | Chinese balance-sheet reading + Chinese-commodity/row-label mapping + 2023 column + grain_share |
| `prov_data.py` | Provincial `Data` construction (national control total × provincial share, caliber correction, household split, transport wedge, base recompute, national-reproduction self-check) |
| `prov_model.py` | `RegionalModel` (sum of per-province forwards + FB semismooth-Newton regional solve) |
| `prov_simulate.py` | `run_regional()` (base year + 2026–2035 recursion, driven by national growth rates) |
| `prov_output.py` | Result-table construction (DataFrames) |
| `run_prov.py` | v1 regional-model driver → `output/` |
| `transport.py` | Interprovincial freight table + price wedge (`DIST_KM`, rates, 35% cap) |
| `prov_world.py` | prov↔nation↔world three-level coupling (`Integrated`, deviation linking, damped Gauss–Seidel, `_WorldChina`) |
| `run_prov_world.py` | Three-level coupling driver → `output_world/` |
| `README.md` | Module overview |
| `docs/TECHNICAL_REPORT.zh.md` / `.en.md` | This technical report |

**Dependencies (not modified, only called)**: `../casm_python` (the CASM-Python engine: `Data/Calibration/Model/YearParams/Growth`) · `../casm_world` (CASM-World / PEATSim world block) · `../各省平衡表/*.xlsx` (31-province 2015–2023 balance sheets)

**Related modules**: `base/` (CASM Python baseline) · `base_land/` (national total-cropland constraint) · `grid/` (gridded crop-land competition) · `casm_world/` (China + world coupled model)
