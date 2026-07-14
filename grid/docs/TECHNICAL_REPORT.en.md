# CASM Gridded Crop-Land Competition Module — Technical Report (grid)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/grid/` · **Repo**: `git@github.com:xinru-han/casm_py.git`

---

## 1. Background and Problem

The CASM Python port sets crop area through log-linear national supply equations. This module was branched from `base_land/`, but grid mode and the national `land_limit` are currently mutually exclusive; the reason is documented in §8. The spatial gap remains:

> **When a crop's area expands, the model cannot say which regions the extra land comes from or which crop it displaces; nor do crops have "advantage vs disadvantage zones" — expanding is equally easy everywhere.**

Reality differs: soybean expansion in Heilongjiang displaces local maize, while in the Huang-Huai-Hai plain it displaces wheat; a crop takes land easily where its GAEZ suitability is high and loses out where it is low. This module introduces that **geographic-competition logic** into CASM by making selected crops "gridded" — area expansion becomes a cell-by-cell contest for fixed cropland.

**Scope** (confirmed with the user): gridding is **limited to the four major crops** — rice, wheat, maize, soybean (only these four have locally cached GAEZ suitability); the other 11 crops keep CASM's national EAP response. Coupling uses **two-way endogenous equilibrium** (prices ↔ areas solved jointly, not one-way scenario injection).

---

## 2. Data

| Dataset | Use | Source |
|---|---|---|
| SPAM2020 V2r2 physical area | Per-cell base area `A0(k,c)` of the 4 crops; `L_k` is their sum, not all cropland | Harvard Dataverse (placed locally at `/root/data/数据/SPAM2020/`) |
| GAEZ v4 Theme4 `yx` (attainable yield) / `si` (suitability) | Per-cell productivity / comparative-advantage signal | FAO GAEZ (local cache for rcw/whe/mze/soy) |
| Natural Earth admin-0 / admin-1 | China mask + cell→province assignment (32 provinces) | naturalearthdata.com |

**Alignment**: SPAM and GAEZ share the same 5-arcmin global grid (2160×4320, EPSG:4326, -180..180 / -90..90), so the layers stack cell-for-cell with no resampling. `build_grid.py` clips **75,836 China cells** containing any of the four crops (~9 km resolution), totalling **75.4 Mha**, and writes `griddata/china_grid.npz` (~2 MB, committed with the repo so SPAM need not be re-downloaded).

**SPAM version auto-detection**: `build_grid.py` prefers SPAM2020 and falls back to SPAM2010 if absent (override via the `SPAM_DIR` env var); filenames are matched by glob, so both `spam2020V2r2_..._A_MAIZ_A.tif` and `spam2010V2r0_..._A_MAIZ_A.tif` patterns are recognised.

**Engineering note**: rasterio installed via the Tencent mirror, but shapely failed on all mirrors; the China mask and province raster are built by feeding GeoJSON dicts directly to `rasterio.features.rasterize`, avoiding the shapely dependency.

---

## 3. Mechanism: In-Cell Logit Land Competition

Each cell k holds a **fixed four-crop physical footprint** `L_k` (the sum of the four SPAM crop areas). That land is split among the four crops by a logit whose deterministic term is a **relative gross-revenue signal** (price × attainable-yield index, with no explicit cost term):

$$
q_c = \frac{PX_c(1+\text{premium}_c)/PX0_c}{\operatorname{GM}_{c'}[PX_{c'}(1+\text{premium}_{c'})/PX0_{c'}]},
\qquad
u(k,c) = \underbrace{\frac{yx(k,c)}{\bar{yx}_c}}_{\text{relative suitability}} \cdot q_c
$$

$$
s(k,c) = \frac{b(k,c)\,\exp\!\big(\theta_c\, u(k,c)\big)}{\sum_{c'} b(k,c')\,\exp\!\big(\theta_{c'}\, u(k,c')\big)}, \qquad \sum_c s(k,c)=1
$$

$$
P_c(PX) = \sum_k L_k\, s(k,c) \quad\text{(national physical area)}, \qquad AC_c(PX) = \kappa_c\, P_c(PX) \quad\text{(national sown area, CASM)}
$$

Parameters and calibration:

| Parameter | Meaning | Calibration target |
|---|---|---|
| `b(k,c)` | Per-cell base preference | Shares at base prices **reproduce SPAM's observed pattern exactly** → `P_c` = SPAM area, `AC_c` = CASM base `AC0` (machine precision) |
| `θ_c` | Sensitivity of share to revenue | Four values calibrated jointly so **national own-price area elasticity = CASM `EAP(c,c)`** |
| `κ_c = AC0_c / P0_c` | Harvested/physical (cropping-intensity) ratio | Computed directly from base data; the four crops are **[1.594, 1.562, 1.364, 1.123]** |
| `yx/ȳx` | Relative suitability | Concentrates expansion in advantage zones; yield/climate shocks reallocate land |
| `premium_c` | Per-crop producer-support premium (e.g. target-price subsidy) | Policy lever: farmers allocate land as if the price were `PX·(1+premium)` |

**Key property**: dividing effective price ratios by their four-crop geometric mean makes allocation homogeneous of degree zero: multiplying all four prices by the same factor leaves every share unchanged. The four `θ` values are solved jointly to retain the four target own elasticities under that normalisation. Cross-crop elasticities and the geographic ceiling are **not matched to CASM's EAP submatrix — they emerge endogenously** from adding-up and cell overlap. Raising one crop's relative price bids land away from its neighbours, especially where its GAEZ yield is high.

---

## 4. Coupling with the MCP: Two-Way Endogenous Equilibrium

The map `PX → AC` is **closed-form and differentiable** (a logit-weighted sum), so it plugs straight into `Model.forward`: after the national areas are computed, the four crops' `AC` are replaced by `grid.national_area(PX)`.

Crucially, **the MCP unknown groups are unchanged (`PX`, `QM`, `QE`)**: the grid is a spatial area-supply function, and equilibrium prices make national demand meet this geographically bounded supply. Prices and areas are solved jointly through the semismooth Newton iteration until consistent — a **two-way endogenous equilibrium**, not exogenous areas pushed in one-way. A policy shock (e.g. a soybean premium) therefore causes spatial area reallocation → production change at CASM's national yield → price/trade adjustment → feedback onto area. GAEZ `yx` affects allocation utility only; the current code does not aggregate it into `YC`.

Code path: `model.attach_grid(grid)` records the four crops' indices `i_grid` within C; in `forward()`, `AC[i_grid] = grid.national_area(px[i_grid])`. `simulate.run_base(use_grid=True, grid_kwargs=...)` wires it up.

---

## 5. Usage

```bash
python3 build_grid.py    # once: SPAM+GAEZ+provinces → griddata/china_grid.npz
python3 compare.py       # grid off still matches GAMS 8798 cells (regression)
python3 run_grid.py                    # three scenarios: NAT / GRID / soybean support
python3 run_grid.py --soy-premium 0.4  # custom soybean support strength
```

Programmatic interface:

```python
from casm.simulate import run_base
# grid baseline
d, cal, m, res = run_base(CASM_DIR, use_grid=True)
# soybean-revitalisation scenario: +25% support
d, cal, m, res = run_base(CASM_DIR, use_grid=True,
                          grid_kwargs={"premium": {"SOYS": 0.25}})
m.grid.cell_area(res["PX"]["2035"][m.i_grid])   # per-cell area of each crop (10k ha)
```

`use_grid=False` (default) is exactly equivalent to `base_land/`.

`use_grid=True` with a non-empty `land_limit` raises `ValueError`. Silently combining them would be incorrect because the fixed four-crop pool has no fallow/outside-land alternative through which `PLAND` could contract physical area.

---

## 6. Validation Results (SPAM2020 V2r2)

**Regression and numerical checks**: `use_grid=False` matches GAMS across all 8798 reference cells. At grid calibration, base-year CASM `AC0` is reproduced with zero absolute error; centred finite differences reproduce the four own-price elasticities (0.20 / 0.30 / 0.39 / 0.29) with maximum error `6.4e-9`. Multiplying all four prices by factors from `1e-9` to `1e9` leaves area unchanged. Cell areas aggregate to national areas within `8.1e-11` (10k ha), and multiplying any one price by `1e9` still produces finite shares whose rows sum to one.

The full numerical 4×4 grid elasticity matrix is deliberately **not** a reproduction target for the national EAP submatrix: its maximum elementwise difference from that submatrix is `0.361`. The cross effects are the adding-up and spatial-overlap implications of this fixed four-crop pool, not independently calibrated CASM cross elasticities.

**Cross-crop competition emerges endogenously** (no cross elasticity set; all from grid geographic overlap): maize price +10% → national maize area rises, displacing wheat/soybean/rice, ranked by geographic overlap.

**Soybean-revitalisation scenario** (+25% producer support):
- National soybean area **+7.0% (+72.3 10k ha)**; maize falls by 126.3, while wheat and rice rise by 39.2 and 5.0 10k ha, respectively;
- **Spatial landing**: **Heilongjiang gains the most soybean (+24.48 10k ha, with maize −33.31)**, followed by Anhui, Sichuan, Henan, Inner Mongolia, and Hubei;
- About **15%** of positive soybean expansion lands in the top-10% most GAEZ-suitable cells. GAEZ affects spatial allocation only, not the CASM yield equation, so this is a location diagnostic rather than a yield effect.

**Data-version sensitivity**: relative to 2010, SPAM2020 shows a markedly larger maize footprint (**3295 vs 2651** 10k ha), reflecting China's real 2010→2020 maize expansion; κ was recalibrated accordingly. Switching to 2020 adds Inner Mongolia as a real soy–maize frontier in the soybean scenario.

**Convergence**: the maximum residual across all 11 years and three scenarios is `1.01e-11`; runtime depends on hardware and grid size.

---

## 7. Outputs (output/)

| File | Content |
|---|---|
| `grid_national.csv` | Per-year national area of the 4 crops: NAT / GRID / soybean scenario |
| `grid_by_province.csv` | Final-year per-province crop areas and scenario deltas (province maps) |
| `grid_by_cell.csv` | Final-year per-cell (lon/lat + province) crop areas, GRID vs scenario (raster maps) |

---

## 8. Limitations and Extensions

- **Only the four major crops are gridded** (GAEZ caches only these four); the other 11 crops keep CASM's national EAP response. With more GAEZ crop layers downloaded, the `CROPS` dict extends directly.
- `L_k` covers only the four gridded crops. Other crops have no spatial footprint here and continue to expand/contract through national EAP equations without competing for this pool; this is a partial land market.
- With `entry=0` (default) a crop does not enter cells where it was absent in the base year → exact base reproduction; `grid_kwargs={"entry":1e-3}` lets crops enter empty but suitable cells a little (relaxing geographic rigidity).
- Suitability uses the GAEZ historical baseline (1981–2010, rainfed, high-input). Replacing it can change land allocation, but climate-driven yield effects require an additional grid-to-national yield aggregation. SPAM2020 also predates the CASM 2025 base; `κ` reconciles national area only, not the spatial vintage.
- Grid mode cannot yet be combined with `land_limit`. A coherent joint closure needs an outside/fallow option (or an explicit cropping-intensity response) before the national scarcity index can reduce the four-crop physical pool.
- Shares are evaluated with a log-space stable softmax. Inputs are checked for finite positive prices, valid premiums, array dimensions and `Σ_c A0(k,c)=L_k`; province output includes an `UNASSIGNED` row so boundary cells are not dropped from accounting.

---

## 9. Change Manifest (relative to base_land/)

| File | Change |
|---|---|
| `build_grid.py` | New: SPAM+GAEZ+provinces → `griddata/china_grid.npz` (SPAM2020 preference/fallback, raster-alignment checks, all-SPAM-crop diagnostic within selected cells) |
| `casm/gridalloc.py` | New: `GridAllocator` (logit spatial land competition, b/θ/κ calibration + premium policy lever) |
| `casm/model.py` | `attach_grid()`; `forward()` replaces the EAP response with grid areas for the four crops |
| `casm/simulate.py` | `run_base(..., use_grid=, grid_kwargs=)` |
| `run_grid.py` | New: NAT/GRID/soybean three-run comparison and spatial output |
| `griddata/china_grid.npz` | New: 75,836-cell prebuilt data (committed with the repo) |

**Related modules**: `base_land/` (separate national aggregate-sown-area closure) · `base/` (CASM Python baseline) · `casm_prov/` (provincial CASM)
