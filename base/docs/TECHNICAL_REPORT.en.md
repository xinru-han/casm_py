# CASM Python Baseline Model — Technical Report (base)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/base/` · **Repo**: `git@github.com:xinru-han/casm_py.git`

---

## 1. Background and Objective

CASM (China Agricultural Sector Model) is a **recursive-dynamic, partial-equilibrium, trade** model of China's agricultural sector. The original is written in GAMS (`CASM20260514`, v2.2.8) and solves a mixed complementarity problem (MCP) with PATH: base year 2025 and recursive projection 2026–2035. The workbook contains 47 commodity labels; 29 commodities are active market-clearing rows, including 15 crops with area equations.

This module, `base/`, is an **equation-consistent Python port** of that GAMS version, and it is the **authoritative baseline** for the entire `casm_py` repository — every other module (`base_land/` national sown-area constraint, `grid/` gridded land competition, `casm_prov/` provincial model, the `casm-world` joint model, etc.) builds on top of `base/`. This report is therefore the **canonical reference** for the CASM Python family.

There is exactly one objective, and it has been met:

> **Reproduce the GAMS/PATH output `3RESULTCOM.XLSX` exactly, in pure Python, with no GAMS installed.**

Reproduction precision: **8798 cells all checked, maximum deviation 1.7e-07** — i.e. the magnitude of the two solvers' convergence tolerances, not any model-level difference. The Python port reads the original Excel inputs (`0DATA.XLSX`, `2SIMULATION.XLSM`, `1PARAMETER.XLSX`) directly through a reader that emulates GDXXRW semantics, so **no GAMS runtime is required**. A full solve (base year + 10 projection years) takes about **13 seconds**.

**Scope**: `base/` does a **faithful port only** — it introduces no mechanism absent from GAMS. Every "more realistic" extension (total-land rigidity, spatial competition, provincial disaggregation) is deferred to downstream modules, so that the cell-by-cell correspondence between `base/` and the GAMS source stays uncontaminated.

---

## 2. Correspondence to the GAMS Source

The Python side mirrors the GAMS `.GMS` file structure exactly — one GAMS stage per Python module — to make section-by-section comparison and regression straightforward:

| GAMS file | Python module | Content |
|---|---|---|
| `0DATA.GMS` + `0DATA.XLSX` | `casm/data.py` | Balance-sheet import, trade net-out, balance check (QBA10) |
| `1CALIBRATION.GMS` | `casm/calib.py` | IO coefficients, dynamic sets, equation-constant calibration |
| `2MODEL.GMS` | `casm/model.py` | Single-year MCP model and solver |
| `BASE.GMS` + `2SIMULATION.XLSM` | `casm/simulate.py` | Exogenous growth rates, 2026–2035 recursive loop |
| `4OUTPUT.GMS` + `1PARAMETER.XLSX` | `casm/output.py` | Result tables, carbon emissions, dietary energy |
| GDXXRW calls | `casm/gdxxrw.py` | Read Excel by INDEX-sheet semantics (GDXXRW emulation) |

**GDXXRW emulation**: GAMS originally uses the `GDXXRW` tool to turn Excel ranges into GDX parameters, relying on the workbook's `INDEX` sheet to declare, for each symbol, which sheet / block / dimensions to read. `casm/gdxxrw.py` reads that same `INDEX` sheet and parses each Excel block into a dimension-keyed dict with identical semantics, so every parameter on the Python side is cell-for-cell identical to what GAMS `$LOAD` produced.

**Two GAMS source "quirks" are preserved on purpose** (without them the cells will not align — this is faithful reproduction of GAMS behaviour, not a typo):

```
EST0('COTT',T) = SUGA0('ENDSTK',T)
YC0('SUGB')    = QX0('SUGC') / AC0('SUGB')
```

The first writes the sugar (`SUGA`) end-stock observation into cotton (`COTT`); the second computes sugar-beet (`SUGB`) yield using sugar-cane (`SUGC`) production divided by beet area. This is how the GAMS is written, and the Python copies it verbatim to keep the numbers identical.

---

## 3. Model Structure and Equations

### 3.1 Overall logic: given prices, every other variable is forward-computable

The central insight of CASM (and the basis of the Python reduction) is that **once producer prices `PX` are given, all other model variables follow recursively from the behavioural equations** — area `AC`, yield `YC`, output `QX`, livestock supply, food/feed/processing/crush demand, loss, stock change, without exception. `Model.forward(px, yp)` in `casm/model.py` is this forward map; it returns the full set of cell-wise model variables.

The main behavioural equations (all log-linear, constant-elasticity):

| Variable | Equation (schematic) | Notes |
|---|---|---|
| Yield `YC` | `YC = AY · PX^EYP` | Own-price yield response, elasticity `EYP` |
| Area `AC` | `AC = AA · exp(EAP · log PX)` | Cross-price area response, elasticity matrix `EAP` |
| Crop output `QX` | `QX = YC · AC` | Yield × area |
| Livestock `QX` | Solved in closed form from supply index `ASM·exp(ESP·logPX)` and feed cost `FECOST` | Endogenous feed cost |
| Food demand `QDF` | `AFH · exp(EDFPH·logPD) · INCPC^EDFIH`, per household type H then × population | Price elasticity `EDFPH` + income elasticity `EDFIH` |
| Feed demand `QDL` | `Σ AFE · IOXL · QX(livestock)` | Feed-input coefficient × livestock output |
| Processing demand `QDP` | `AP · PD^ELAP · GDP^ELAGDP · POP^ELAPOP` (sugar crops instead use `ASUG·(PX_SUGA/PX)^SUGOUTELA`) | Processed-product demand |
| Crush demand `QDC` | Back-computed from meal output via extraction rate `IOMEAL` | Meal output → oilseed |

The livestock-supply step is worth spelling out: it **substitutes the feed cost `FECOST` in closed form**, avoiding `FECOST` as an extra variable as in GAMS. When feed cost `kcost>0` and input elasticity `η>0`, output is

```
QX_lvs = ( Plvs · kcost^η )^(1/(1-η))
```

with `Plvs = ASM·exp(ESP·logPX)`; the degenerate `kcost=0, η=0` case reduces to `QX_lvs = Plvs`. This is solved analytically inside `forward` with no extra iteration.

### 3.2 Market clearing and trade: the true unknowns

The forward map collapses the variable space down to just three groups of unknowns — **producer price `PX`, imports `QM`, exports `QE`**. They are pinned down by the following complementarity conditions (MCP), whose equation–variable pairing matches GAMS exactly:

$$
\text{TRADEEQ}(c):\quad QX_c + QM_c - QE_c - QDT_c = 0 \quad\perp\quad PX_c\ \text{free}
$$

$$
\text{EXPTEQ}(c):\quad PX_c - PWE_c\cdot EXCH\cdot(1-MARGWE_c) \ge 0 \quad\perp\quad QE_c \ge 0
$$

$$
\text{IMPTEQ}(c):\quad PWM_c\cdot EXCH\cdot(1+MARGWM_c) - PD_c \ge 0 \quad\perp\quad QM_c \ge 0
$$

where `QDT` is total demand (food + feed + seed + processing + crush + other + loss + stock change), `PD = PX·(1+MARGD)` is the domestic sales price, `PWE/PWM` are the world FOB/CIF prices, `EXCH` is the exchange rate, and `MARGWE/MARGWM/MARGD` are the various trade and distribution margins.

- **TRADEEQ** is domestic market clearing (supply + imports − exports = total demand), paired with the free variable `PX`;
- **EXPTEQ** is the export-parity condition: exports `QE` become positive only when the domestic price rises above export parity;
- **IMPTEQ** is the import-parity condition: imports `QM` become positive only when the CIF import price falls below the domestic price.

### 3.3 Special handling of oils/meals and fixed base-year trade

Oil (`COIL`) and meal (`CMEAL`) output does not run through area–yield but is back-computed from the demand gap, with **base-year trade held fixed** (`QMM/QMO/QEM/QEO` taken from base-year `QM0/QE0`): meal output = feed demand − base imports + base exports; oil output = food demand − base imports + base exports. Crush demand `QDC` is then back-computed from meal output via the extraction rate `IOMEAL`. The sugar chain (`SUGA/SUGB/SUGC`) with the `MPSUGCRPA` map converts sugar-crop processing demand `QDP` into sugar output via `IOSUG`. These directly reproduce `2MODEL.GMS` §2.1.2.

### 3.4 Structural self-consistency assertions

`Model.__init__` nails down the "equivalence of the reduction" **variable by variable** with a battery of assertions, guaranteeing the Python variable–equation pairing matches the GAMS MCP exactly:

- `PXFREE == IQDT`: commodities with a free price are exactly those with a TRADEEQ clearing equation;
- every `IQDT` row has a corresponding `PD` (used by IMPTEQ);
- every positive base-year processing demand is covered by some equation (`IQDPM` or sugar crops);
- feed demand only appears for `CFEED` commodities, crush demand only for oilseeds;
- no elasticity may point at a commodity whose price is zero (`~PXFREE`).

These assertions run when `Model` is constructed, turning "GAMS↔Python structural alignment" into an explicit runtime check.

---

## 4. Solution Method

GAMS solves the above MCP with **PATH**. The Python port does not reproduce PATH; instead it exploits the forward-computability of §3.1 to reduce the whole yearly system to an **equivalent core system in only `PX, QM, QE`**, then solves it with a **Fischer–Burmeister semismooth Newton method** (`residual` / `solve_year` / `_jacobian` in `casm/model.py`).

**Residual construction**: the unknowns are solved in log-price space `z=[log PX, QM, QE]` (keeping prices strictly positive). The market-clearing residual is simply `(QX+QM−QE−QDT)/scale_q`; the two complementarity conditions are smoothed with the Fischer–Burmeister function:

$$
\phi_\varepsilon(a,b) = \sqrt{a^2+b^2+\varepsilon} - a - b
$$

using `(QM, import-parity gap)` and `(QE, export-parity gap)` as the `(a,b)` pairs. The unsmoothed function (`ε=0`) is exactly equivalent to non-negativity and complementarity; the code uses `ε=1e-24`, so it solves an immaterial numerical smoothing (`ab≈ε/2`) rather than claiming literal equality at machine precision. Residuals are divided by `scale_q/scale_p` for dimensional conditioning.

**Newton iteration**: numerical Jacobian (forward difference, step `1e-7·max(1,|z_j|)`) + line search (Armijo-type, accepting either a 2-norm or an infinity-norm decrease), with the log-price step capped at `2.0` to prevent runaway. Convergence criterion `|F|_∞ < 1e-10`; a final `|F|>1e-7` raises an error.

**Precision comparison**: per-year precision is `|F|<1e-10`, **far tighter than PATH's default tolerance** — which is why the overall reproduction's maximum deviation sits at the 1.7e-07 level (PATH's convergence residual, not the Python side's).

The reduction's equivalence is not "roughly equivalent" but **asserted variable by variable** (§3.4): every dropped equation is an `=E=` definition whose left-hand variable appears nowhere upstream, so eliminating it loses no degrees of freedom.

---

## 5. Scenario (SIM) Interface

Scenarios other than BASE work exactly as in GAMS's `SIM1–SIM8.GMS`: **by adjusting exogenous growth rates**, changing no equations. `run_base` accepts `growth_overrides`, whose keys are growth-rate symbol names and whose values map "dimension key without the SIM label → growth rate in percent":

```python
from casm.simulate import run_base

# e.g. set rice yield growth to 2%/yr for 2026-2035 (percent, same unit as 2SIMULATION.XLSM)
overrides = {"AYGR0": {("RICE", str(y)): 2.0 for y in range(2026, 2036)}}
d, cal, m, res = run_base(CASM_DIR, growth_overrides=overrides)
```

Overridable growth rates (dimensions as in GAMS, all percent/year):

| Symbol | Meaning | Dimensions |
|---|---|---|
| `AYGR0` | Yield growth | C×T |
| `AAGR0` | Area growth | C×T |
| `ASMGR0` | Livestock-supply growth | C×T |
| `ASUGGR0` | Sugar-crop growth | C×T |
| `AFHGR0` | Food-demand growth | C×H×T |
| `AFEGR0` | Feed-demand growth | CFEED×CLVS×T |
| `APGR0` | Processing-demand growth | C×T |
| `IOMEALGR0` | Meal-extraction-rate growth | CMEAL×COILSD×T |
| `IOXWGR0` | Loss-rate growth | C×T |
| `IOSTVGR0` | Stock-rate growth | C×T |
| `PWMGR0` / `PWEGR0` | World CIF/FOB price growth | C×T |
| `POPHGR0` | Population growth | H×T |
| `INCPCGR0` | Per-capita income growth | H×T |
| `GDPGR0` | GDP growth | T |
| `EXCHGR0` | Exchange-rate growth | BVAR×T (normally key `("USD", year)`) |

**Recursive mechanism**: the `Growth` class loads the growth-rate tables from `2SIMULATION.XLSM`; `overrides` rewrite the relevant cells in place after loading — matching `SIM1.GMS`'s modification of the BASE assumptions verbatim. In the projection loop `for t in TC` (2026–2035), each exogenous parameter is recurred from the previous year's value times `(1+growth rate)`, then that year's MCP is solved.

The override interface validates the scenario, symbol, key dimensionality and the actual commodity/year domain loaded from `2SIMULATION.XLSM`; misspelled keys therefore cannot be inserted and then silently ignored by the projection loop. It also rejects non-finite rates and rates `<= -100%`, which would make a recursively positive level zero or negative. `MMGR0` is loaded by the source GAMS but never applied in `BASE.GMS`; it is therefore explicitly rejected rather than silently accepted as an ineffective override.

**Return value**: `run_base` returns `(d, cal, m, res)`, where `res[name][t]` holds all yearly variables (`QX, AC, YC, QM, QE, QDF, QDFH, QDFHPC, QDL, QDS, QDP, QDC, QDO, QDW, STV, QDT, PX, PD, QDFPC` plus `POPH/INCPC/GDPT`). `casm.output.Output(...).all_sheets()` organises any run into the `3RESULTCOM` result tables as a dict of DataFrames — the exact interface a planned web frontend needs.

---

## 6. Validation

Three layers of checking, all passing:

**Data layer (0DATA / QBA10 balance check)**: `casm/data.py`'s balance-sheet import and trade net-out, followed by the QBA10 balance check, match GAMS **exactly** — `POTA` (potato) is −14.7 (same on the GAMS side; a known imbalance in the source data), all other commodities ~1e-12 (machine precision).

**Solve layer (11 MCP solves)**: base year 2025 + projection 2026–2035, **all 11 solves converge**, each year at `|F|<1e-10`; the GAMS `CASM.lst` likewise shows 11× `MODEL STATUS 1 Optimal`, one-to-one per year.

**Result layer (compare.py cell-by-cell)**: `compare.py` compares **53 result tables cell-by-cell** against `3RESULTCOM.XLSX`; **all 8798 reference cells match**, maximum deviation **1.74e-07** (= solver convergence tolerance, not model error). A missing reference cell, non-finite result, changed reference-cell count or numerical difference makes the command fail with a non-zero exit status.

| Layer | What is checked | Result |
|---|---|---|
| Data | QBA10 balance check | Matches GAMS (POTA −14.7, rest ~1e-12) |
| Solve | 11 MCP solves (2025 + 2026–2035) | All converge, `|F|<1e-10`; GAMS 11× Optimal |
| Result | 53 tables / 8798 cells | All match, max deviation 1.74e-07 |

---

## 7. Limitations and Extensions

- **`base/` deliberately does a faithful port only**: no total-land constraint, no spatial competition, no provincial disaggregation — nothing absent from GAMS. This is a design choice — it preserves cell-by-cell comparability with GAMS and leaves "more realistic" extensions to downstream modules.
- **National, single-region**: one national market, no inter-provincial differences, no inter-provincial transport. Provincial demand is served by `casm_prov/`.
- **Area response has no geographic landing**: area comes from a log-linear EAP response and cannot say where expansion draws land from or which crop it displaces. Spatial competition is added by `grid/`.
- **No total-sown-area rigidity**: each crop's area responds to prices independently; aggregate sown area has no ceiling. The national sown-area constraint is added by `base_land/`.
- **Two GAMS quirks preserved verbatim** (§2's `EST0` / `YC0('SUGB')`): faithful reproduction of GAMS behaviour; if the upstream GAMS is corrected, the Python must follow.
- **World prices exogenous**: `PWE/PWM` evolve by exogenous growth rates; China does not affect world prices. Endogenising the world side is added by the `casm-world` joint model.

How downstream modules relate to this one:

| Module | What it adds on top of `base/` |
|---|---|
| `base_land/` | National total-sown-area constraint (AGMEMOD-inspired `ALIM⊥PLAND`) |
| `grid/` | 5-arcmin gridded spatial land competition for the four major crops (SPAM+GAEZ) |
| `casm_prov/` | 31-province disaggregation, three-tier province↔nation↔world coupling |
| `casm-world` | Joint with the PEATSim world model, world prices endogenous |

---

## 8. File Manifest

| File | Content |
|---|---|
| `casm/gdxxrw.py` | GDXXRW emulation: read Excel blocks by the `INDEX` sheet into dimension-keyed dicts |
| `casm/data.py` | `0DATA.GMS`: balance-sheet import, trade net-out, QBA10 balance check, set definitions |
| `casm/calib.py` | `1CALIBRATION.GMS`: IO coefficients, dynamic sets, equation-constant calibration |
| `casm/model.py` | `2MODEL.GMS`: single-year MCP (`forward` map + FB semismooth Newton solver + structural assertions) |
| `casm/simulate.py` | `BASE.GMS`: exogenous growth-rate loading (`Growth`) + 2026–2035 recursive loop (`run_base`) + SIM override interface |
| `casm/output.py` | `4OUTPUT.GMS`: result tables, carbon emissions, dietary energy organised into 3RESULTCOM layout |
| `run_base.py` | CLI entry: solve BASE and write results (~13 s) |
| `compare.py` | Cell-by-cell comparison against GAMS `3RESULTCOM.XLSX` (8798-cell regression) |
| `README.md` | Quick start and correspondence overview |
| `output/3RESULTCOM_PY.XLSX` | Result workbook (copy of the original template, values written by Python) |
| `output/results_long.csv` | Long-format results (sheet, row, year, value) for website / other-model consumption |

**Dependencies**: `numpy pandas openpyxl` (Python ≥3.10). The GAMS data directory defaults to `/root/data/CASM/CASM20260514`, overridable via the `CASM_DIR` env var. **No GAMS installation required.**

**Related modules**: `base_land/` (national total-sown-area constraint) · `grid/` (gridded land competition) · `casm_prov/` (provincial CASM) · `casm-world` (China+world joint model) — all built on this `base/` module.
