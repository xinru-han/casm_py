# CASM Gridded Crop-Land Competition Module — Technical Report (grid)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/grid/` · **Repo**: `git@github.com:xinru-han/casm_py.git` (main, commit a54371e)

---

## 1. Background and Problem

The CASM Python port sets crop area through log-linear national supply equations. Even with `base_land/`'s national total-cropland constraint (which this module inherits), a spatial gap remains:

> **When a crop's area expands, the model cannot say which regions the extra land comes from or which crop it displaces; nor do crops have "advantage vs disadvantage zones" — expanding is equally easy everywhere.**

Reality differs: soybean expansion in Heilongjiang displaces local maize, while in the Huang-Huai-Hai plain it displaces wheat; a crop takes land easily where its GAEZ suitability is high and loses out where it is low. This module introduces that **geographic-competition logic** into CASM by making selected crops "gridded" — area expansion becomes a cell-by-cell contest for fixed cropland.

**Scope** (confirmed with the user): gridding is **limited to the four major crops** — rice, wheat, maize, soybean (only these four have locally cached GAEZ suitability); the other 11 crops keep CASM's national EAP response. Coupling uses **two-way endogenous equilibrium** (prices ↔ areas solved jointly, not one-way scenario injection).

---

## 2. Data

| Dataset | Use | Source |
|---|---|---|
| SPAM2020 V2r2 physical area | Per-cell base area `A0(k,c)` of the 4 crops, cell cropland `L_k` | Harvard Dataverse (placed locally at `/root/data/数据/SPAM2020/`) |
| GAEZ v4 Theme4 `yx` (attainable yield) / `si` (suitability) | Per-cell productivity / comparative-advantage signal | FAO GAEZ (local cache for rcw/whe/mze/soy) |
| Natural Earth admin-0 / admin-1 | China mask + cell→province assignment (32 provinces) | naturalearthdata.com |

**Alignment**: SPAM and GAEZ share the same 5-arcmin global grid (2160×4320, EPSG:4326, -180..180 / -90..90), so the layers stack cell-for-cell with no resampling. `build_grid.py` clips **75,836 China cells** containing any of the four crops (~9 km resolution), totalling **75.4 Mha**, and writes `griddata/china_grid.npz` (~2 MB, committed with the repo so SPAM need not be re-downloaded).

**SPAM version auto-detection**: `build_grid.py` prefers SPAM2020 and falls back to SPAM2010 if absent (override via the `SPAM_DIR` env var); filenames are matched by glob, so both `spam2020V2r2_..._A_MAIZ_A.tif` and `spam2010V2r0_..._A_MAIZ_A.tif` patterns are recognised.

**Engineering note**: rasterio installed via the Tencent mirror, but shapely failed on all mirrors; the China mask and province raster are built by feeding GeoJSON dicts directly to `rasterio.features.rasterize`, avoiding the shapely dependency.

---

## 3. Mechanism: In-Cell Logit Land Competition

Each cell k holds a **fixed** amount of cropland `L_k` (SPAM current state, the sum of the four crops' area). That land is split among the four crops by a logit whose deterministic term is a **per-hectare expected-revenue index**:

$$
u(k,c) = \underbrace{\frac{yx(k,c)}{\bar{yx}_c}}_{\text{relative suitability}} \cdot \underbrace{\frac{PX_c\,(1+\text{premium}_c)}{PX0_c}}_{\text{relative price}}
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
| `θ_c` | Sensitivity of share to revenue | **National own-price area elasticity = CASM `EAP(c,c)`** |
| `κ_c = AC0_c / P0_c` | Harvested/physical (cropping-intensity) ratio | Computed directly from base data; the four crops are **[1.594, 1.562, 1.364, 1.123]** |
| `yx/ȳx` | Relative suitability | Concentrates expansion in advantage zones; yield/climate shocks reallocate land |
| `premium_c` | Per-crop producer-support premium (e.g. target-price subsidy) | Policy lever: farmers allocate land as if the price were `PX·(1+premium)` |

**Key property**: cross-crop elasticities and the geographic ceiling are **not set exogenously — they emerge endogenously**. Raising one crop's price bids land away from its neighbours cell by cell, and it gains most where its GAEZ yield is high. This is exactly the "strong in advantage zones, outcompeted in disadvantage zones" logic, driven entirely by data (SPAM base + GAEZ suitability) with no hand-set cross elasticities.

---

## 4. Coupling with the MCP: Two-Way Endogenous Equilibrium

The map `PX → AC` is **closed-form and differentiable** (a logit-weighted sum), so it plugs straight into `Model.forward`: after the national areas are computed, the four crops' `AC` are replaced by `grid.national_area(PX)`.

Crucially, **the MCP unknowns are unchanged (still PX only)**: the grid is a large spatial area-supply function, and equilibrium prices make national demand meet this geographically bounded supply. Prices and areas are solved jointly through the semismooth Newton iteration until consistent — a genuine **two-way endogenous equilibrium**, not exogenous areas pushed in one-way. This is the essential advantage over a "scenario-injection" approach: a policy shock (e.g. a soybean premium) → spatial area reallocation → yield change → price adjustment → feedback onto area, closing the loop.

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

---

## 6. Validation Results (SPAM2020 V2r2)

**Regression**: `use_grid=False` matches GAMS across all 8798 cells; the grid baseline **reproduces CASM `AC0` exactly (relative error 0)** in the base year, and the four own-price elasticities match EAP(c,c) precisely (0.20 / 0.30 / 0.39 / 0.29).

**Cross-crop competition emerges endogenously** (no cross elasticity set; all from grid geographic overlap): maize price +10% → national maize area rises, displacing wheat/soybean/rice, ranked by geographic overlap.

**Soybean-revitalisation scenario** (+25% producer support):
- National soybean area **+6.3% (+67.2 10k ha)**, mainly displacing maize (−43.8) and wheat (−17.6);
- **Spatial landing**: **Heilongjiang gains the most soybean (+23.6 10k ha, almost entirely displacing maize −20.1)**, Anhui/Henan displace wheat, Inner Mongolia/Sichuan displace maize, Hubei displaces rice — consistent with the real Northeast soy–maize rotation and Huang-Huai-Hai wheat–soy competition;
- Expansion concentration: about **16%** of soybean expansion lands in the top-10% most GAEZ-suitable cells, confirming "advantage-zone first".

**Data-version sensitivity**: relative to 2010, SPAM2020 shows a markedly larger maize footprint (**3295 vs 2651** 10k ha), reflecting China's real 2010→2020 maize expansion; κ was recalibrated accordingly. Switching to 2020 adds Inner Mongolia as a real soy–maize frontier in the soybean scenario.

**Convergence**: all three scenarios reach `|F|<1e-10` across the 11 years; a grid run takes ~100 s.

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
- Grid land reallocates only among the four crops; **other cropland in a cell is fixed** (does not compete).
- With `entry=0` (default) a crop does not enter cells where it was absent in the base year → exact base reproduction; `grid_kwargs={"entry":1e-3}` lets crops enter empty but suitable cells a little (relaxing geographic rigidity).
- Suitability uses the GAEZ historical baseline (1981–2010, rainfed, high-input); swapping in future-climate layers enables **land-reallocation-under-climate-change** analysis.
- The grid constraint governs relative allocation among the four crops; its "total rigidity" comes from SPAM's current cropland. It complements `base_land/`'s national total-cropland constraint as two layers (the grid handles spatial destination, `base_land` handles the national total).

---

## 9. Change Manifest (relative to base_land/)

| File | Change |
|---|---|
| `build_grid.py` | New: SPAM+GAEZ+provinces → `griddata/china_grid.npz` (SPAM2020 auto-detect, glob matching, all_spam_codes cropland total) |
| `casm/gridalloc.py` | New: `GridAllocator` (logit spatial land competition, b/θ/κ calibration + premium policy lever) |
| `casm/model.py` | `attach_grid()`; `forward()` replaces the EAP response with grid areas for the four crops |
| `casm/simulate.py` | `run_base(..., use_grid=, grid_kwargs=)` |
| `run_grid.py` | New: NAT/GRID/soybean three-run comparison and spatial output |
| `griddata/china_grid.npz` | New: 75,836-cell prebuilt data (committed with the repo) |

**Related modules**: `base_land/` (national total-cropland constraint, this module's national foundation) · `base/` (CASM Python baseline) · `casm_prov/` (provincial CASM)
