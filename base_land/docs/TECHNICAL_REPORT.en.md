# CASM Aggregate Sown-Area Constraint — Technical Report (base_land)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/base_land/` · **Repo**: `git@github.com:xinru-han/casm_py.git`

---

## 1. Background and Problem

The CASM (China Agricultural Sector Model) Python port is a full rewrite of the original GAMS/PATH model. It expresses the recursive-dynamic partial-equilibrium trade model (2026–2035) as a Mixed Complementarity Problem (MCP), solved with a Fischer–Burmeister semismooth Newton method, and reproduces GAMS `3RESULTCOM.XLSX` cell-for-cell (8798 cells match).

A structural gap in the original model is that **total sown area has no ceiling**. Each crop's area is set independently by a log-linear supply equation, so when prices rise all crop areas can expand simultaneously. The goal of this module is to introduce an aggregate sown-area constraint into the CASM Python port **without modifying `base/`**. CASM `AC` is harvested/sown area, which can exceed physical cropland under multiple cropping; `ALIM` must therefore not be interpreted directly as a statutory physical-cropland red line.

The scarcity-closure idea is inspired by the **AGMEMOD** model located in the same directory; the equation used here is a CASM-specific extension, not an AGMEMOD equation.

---

## 2. Findings on AGMEMOD's Land Closure

AGMEMOD (`/root/data/CASM/AGMEMOD/MODEL/Submodel/Baseline/Equations_XX.gms`) achieves land closure through a set of **hierarchical share identities**:

1. Total agricultural land `TL_AHA` is **exogenous**;
2. Usable agricultural area `UAA = TL − AF − XL` (net of forest and other land) is an identity;
3. Each crop's area = share × UAA, with **all shares summing identically to 1**;
4. Shares adjust softly with each crop's **expected relative returns (EGA)** — a crop with higher expected returns gains share, but because shares sum to 1 it necessarily displaces others.

This is a "fixed total + share competition" *soft* closure, with no hard linear-programming boundary.

**On water constraints**: a full-text audit found that all 137 occurrences of `water`/`irrigat` in AGMEMOD refer to **freshwater-fish products; there is no irrigation-water constraint**. This module therefore introduces only a land constraint, consistent with the user's expectation.

---

## 3. Mathematical Formulation

CASM's area supply is **log-linear**, not share-based, so AGMEMOD's share identities cannot be transplanted directly. We introduce a related "exogenous aggregate cap + common scarcity index" channel with **one complementarity pair per year** in the MCP:

$$
\text{LANDEQ}(t):\quad \text{ALIM}(t) - \sum_c \text{AC}(c,t) \ \ge\ 0 \quad \perp \quad \text{PLAND}(t)\ \ge\ 0
$$

The area-supply equation gains a **land-rent term**:

$$
\text{AC}(c,t) = \text{AA}(c,t)\cdot\exp\!\Big(\sum_{c'} \text{EAP}(c,c')\log \text{PX}(c',t)\ -\ \text{ELND}(c)\cdot\log\!\big(1+\text{PLAND}(t)\big)\Big)
$$

Symbols:

| Symbol | Meaning | Unit |
|---|---|---|
| `ALIM(t)` | Exogenous total sown-area cap (a conceptual analogue, not the same physical measure as AGMEMOD TL/UAA) | 10k ha |
| `PLAND(t)` | Normalised land scarcity/rent index; 0 when the constraint is slack | dimensionless |
| `AC(c,t)` | Sown area of crop c | 10k ha |
| `EAP(c,c')` | (Cross-)price elasticity of area supply | — |
| `ELND(c)` | Elasticity of area w.r.t. land rent, default = own-price elasticity `EAP(c,c)`, floored at 0.05 | — |

**Economic interpretation**: `PLAND` acts as a common proportional land-scarcity index. When total area hits the cap, it rises and, through the rent term, pulls each crop's area down until the sum fits inside `ALIM`. Crops with a larger `ELND` give up more land. Because the variable is dimensionless and the land residual is normalised by `scale_land`, it is **not a monetary shadow price** and should only be compared under an unchanged normalisation. With no `land_limit`, the code path is equivalent to `base/`; with an explicitly slack cap, economic results agree within solver tolerance rather than bit for bit because an extra numerical complementarity pair is present.

---

## 4. Implementation

Changes are made on a copy of the original `base/`, in four places:

| File | Change |
|---|---|
| `casm/model.py` | `forward()` gains a `pland` argument and the rent term; `residual()`/`solve_year()` add one PLAND unknown in constrained years, expressing LANDEQ via the FB residual `F[-1]=fb(pland, gapL)` with `gapL=(ALIM−ΣAC)/scale_land`; `ELND` is built from the own-price elasticity (floored at 0.05) |
| `casm/simulate.py` | `run_base(..., land_limit=None)`; per year `yp.ALIM=land_limit.get(t)`, warm-started from the previous year's `PLAND`; stores `PLAND/TAC/ALIM` |
| `casm/land.py` | **New**: `red_line(d, level, start)` builds a constant cap path (historical API name); `linear_path(d, end_level, start_level)` interpolates from the pre-projection/base-year level to the final-year level |
| `run_land.py` | **New**: baseline-vs-red-line driver, writes per-year totals and per-crop CSVs |

**Solver details**: the land complementarity pair enters the same Fischer–Burmeister residual vector as the trade complementarity pairs (QM/QE) and is solved jointly by the one semismooth Newton method (numerical Jacobian + line search), converging at `|F|<1e-10`. PLAND in each constrained year is warm-started from the previous year's solution, keeping the recursive-dynamic path smooth.

**Interface**:

```python
from casm.data import Data
from casm.simulate import run_base
from casm.land import red_line, linear_path

# Constant cap: total sown area held at the base-year (2025) level
inputs = Data(CASM_DIR)
d, cal, m, res = run_base(CASM_DIR, land_limit=red_line(inputs))
# Or custom per-year caps
_, _, _, custom = run_base(
    CASM_DIR, land_limit={"2030": 17500, "2035": 17000}
)
# Or a linear tightening to 17000 (10k ha)
_, _, _, linear = run_base(
    CASM_DIR, land_limit=linear_path(inputs, 17000)
)

res["PLAND"][t]   # normalised scarcity/rent index
res["TAC"][t]     # constrained total sown area
res["ALIM"][t]    # cap for the year
```

Years absent from `land_limit` are solved unconstrained; omitting the argument is exactly equivalent to `base/`.

---

## 5. Validation Results

**Regression (unconstrained)**:
- Running `compare.py` with no `land_limit` matches GAMS across all **8798 cells** (max|Δ|≈2e-7), and is bit-for-bit identical to `base/`.
- With a **slack** `ALIM` (above the natural total), `PLAND=0`; tested prices and physical quantities agree with the unconstrained solution within about `1e-5` in model units (most differences are much smaller). Gross `QM/QE` can be numerically non-unique when both parity conditions bind, so net trade and market balance are the economically relevant checks.

**Constant sown-area-cap scenario** (`ALIM = 17548.7` 10k ha = the 2025 base-year total sown area, constant over the projection horizon):
- The unconstrained baseline grows to about **17755** 10k ha by 2035;
- With the constraint, total area sits **exactly on the cap** at 17548.7 every year;
- The scarcity/rent index `PLAND` rises monotonically from **0.008** (2026) to **0.040** (2035) as the constraint tightens;
- The land give-up ranks by elasticity: in 2035, **maize −1.52%, rice −0.78%** (higher-elasticity crops give up more land);
- Price transmission: domestic prices of tradables are **anchored** by import/export parity (`PWE·EXCH·(1−MARGWE)` / `PWM·EXCH·(1+MARGWM)`) and stay unchanged; the land-competition pressure shifts to trade-restricted, domestically-priced commodities (e.g. sugar-crop prices rise slightly, **+0.4–0.5%**);
- All three scenarios (baseline / red-line / linear) converge at `|F|<1e-10` across all 11 years.

---

## 6. Limitations and Extensions

- The constraint is a **single national total**, not disaggregated by province or land type (paddy/dryland). A provincial version can be built on top of the provincial CASM (`casm_prov/`).
- It still cannot answer *where, spatially, the extra land comes from* — the separate `grid/` module addresses that question for four crops. The current grid closure is not combined with this cap because its fixed crop pool lacks an outside/fallow alternative.
- `ELND` defaults to the own-price elasticity (floored at 0.05), an explicit modelling assumption rather than an estimated land-supply parameter. Replacing it currently requires setting `Model.ELND` through code before solution; `run_base` has no public elasticity argument.
- No irrigation-water constraint is included (neither does AGMEMOD); a joint land–water constraint could be added as a further complementarity pair by analogy.

---

## 7. File Manifest

```
base_land/
├── casm/
│   ├── model.py       # forward/residual/solve_year gain PLAND and the rent term
│   ├── simulate.py    # run_base(land_limit=...)
│   └── land.py        # New: red_line / linear_path path builders
├── run_land.py        # New: baseline vs red-line comparison
├── compare.py         # Unconstrained regression (cell-for-cell vs GAMS 3RESULTCOM)
├── README.md
├── docs/
│   ├── TECHNICAL_REPORT.zh.md
│   └── TECHNICAL_REPORT.en.md   # this file
└── output/
    ├── land_results.csv   # per-year TAC/ALIM/PLAND
    └── land_by_crop.csv   # per-crop area and price, both scenarios
```

**Related modules**: `base/` (CASM Python baseline) · `grid/` (gridded crop competition, the spatial extension of this constraint) · `casm_prov/` (provincial CASM)
