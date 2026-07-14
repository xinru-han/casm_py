# Provincial CASM Regional-Equilibrium Module: Technical Report

**Code**: `casm_prov/`
**Version**: 2026-07 (audited revision)

## 1. Scope

The national CASM is a single-region agricultural partial-equilibrium model. This module reuses `Data`, `Calibration`, `Model`, `YearParams`, and `Growth` from the repository's `base/casm` package, calibrates supply and demand across 31 provinces, and solves the national price and international trade block jointly.

The module reports provincial output, area, demand, and **net interprovincial inflow**. It does not estimate province-to-province bilateral flows. Provincial elasticities, technical change, and macro growth rates still come from the national model, so results are conditional projections with national behavioural slopes and provincial base levels.

## 2. Time Alignment

Three distinct time conventions must not be conflated:

| Layer | Year | Use |
|---|---:|---|
| Provincial balance sheets | 2023 | Spatial shares for each balance component and the observed direction of domestic transfers |
| National CASM | 2025 | `TBASE`, national control totals, and the starting point for projections through 2035 |
| CASM-World | 2023 | Raw calibration year; solved without China feedback for 2024 and 2025 before coupling |

The model therefore does not jointly reproduce 2023 across all three layers. It uses 2023 provincial structure to allocate national CASM 2025 control totals, then warms the world block from 2023 through 2025 before establishing the link. Regional output covers 2025 and 2026-2035, or 11 years in total.

## 3. Provincial Data Construction

### 3.1 Reading the workbooks

`prov_reader.py` reads the 2023 column from each provincial workbook. Native quantities are in 10,000 tonnes and native areas are in thousand hectares. Raw area is used only to form provincial shares; the model's `AC` is allocated from the national 10,000-hectare control total, so the reader does not directly convert area units.

The main mapped components are output, area, international imports, international exports, food, feed, processing, other use, domestic inflow, and domestic outflow. Oilseed processing is assigned to `QDC`; other processing is assigned to `QDP`.

### 3.2 National control totals

For commodity $c$, component $k$, and province $p$:

$$
X_{pck}^{2025}=X_{ck,\,CASM}^{2025}s_{pck}^{2023},
\qquad \sum_p s_{pck}^{2023}=1.
$$

Each component uses its corresponding workbook signal: output, area, imports, exports, food, feed, processing, or other use. An unitemised commodity, or a component with no usable provincial signal, falls back to the normalised provincial grain-output share.

Seed use `QDS`, loss `QDW`, and stock change `STV` are **not set to zero**. National controls are allocated by area or output shares and enter total demand:

$$
QDT=QDF+QDL+QDS+QDP+QDC+QDW+QDO+STV.
$$

This makes the provincial sum of each component, including `QDT`, reproduce national CASM. The earlier claim that these components were zeroed to avoid double counting did not match the implementation and has been removed.

Food demand is split across four household groups using national household shares. Provincial population shares are renormalised to make their population and GDP totals equal the national controls; income levels retain the national convention.

### 3.3 Recomputing the base

`_recompute_base` rebuilds yield, per-capita food demand, `QDT`, availability, and the balance before determining transport direction. Previously, direction was determined while each province still carried the full national `QDT0`, which incorrectly classified almost every province as a net importer. The audited implementation corrects this ordering.

## 4. National Pool and Interprovincial Transfers

### 4.1 National market

At national hub producer price $P_c$, provincial forward calculations use local prices and aggregate to:

$$
QX_c(P)=\sum_p QX_{pc}(P_p),\qquad
QDT_c(P)=\sum_p QDT_{pc}(P_p).
$$

The national material balance and import/export parity complementarities are:

$$
QX_c+QM_c-QE_c-QDT_c=0,
$$

$$
QM_c\perp PWM_c EXCH(1+MARGWM_c)-PD_c\ge0,
$$

$$
QE_c\perp P_c-PWE_c EXCH(1-MARGWE_c)\ge0.
$$

Fischer-Burmeister functions convert the complementarity conditions to equations. A numerical Jacobian, damped Newton steps, and backtracking solve the system. Free prices are represented in log space; local prices have a strict positive floor, and non-finite quantities or residuals raise errors.

### 4.2 Allocating international gross trade

The national pool solves only national `QM` and `QE`. To construct provincial balances, imports are allocated using base provincial import shares and exports using base provincial export shares. When a commodity has no base gross flow, imports fall back to demand shares and exports to output shares. Diagnostic province subsets are renormalised over the selected provinces.

Let the allocated gross trade be $QM_{pc}$ and $QE_{pc}$. Net interprovincial inflow is:

$$
NRT_{pc}=QDT_{pc}+QE_{pc}-QX_{pc}-QM_{pc}.
$$

Consequently:

$$
QX_{pc}+QM_{pc}+NRT_{pc}=QDT_{pc}+QE_{pc},
\qquad \sum_pNRT_{pc}=0.
$$

The old definition, `QDT_p-QX_p`, included international trade: its national sum equalled net imports and therefore could not be labelled interprovincial trade. The audited output uses the zero-sum definition. Gross-trade allocation is an accounting convention, not an endogenous choice of port or customs district.

## 5. Transport Price Wedge

$$
P_{pc}=P_c+\sigma_{pc}\,rate_c\,distance_p,
\qquad |P_{pc}-P_c|\le0.35P_c^{base}.
$$

The sign $\sigma$ first uses the observed 2023 domestic inflow-minus-outflow direction. When that signal is zero, it uses the calibrated base balance after allocated international imports and exports. An exact zero balance receives no wedge. The scenario rates are CNY 0.15 per tonne-kilometre for bulk commodities and CNY 0.50 for cold-chain or fresh commodities; distance approximates road distance from each provincial capital to Zhengzhou.

The wedge is incorporated into provincial base prices before intercept calibration, so the hub base price still reproduces provincial control quantities. This is a fixed-freight scenario, not a complete spatial-arbitrage model: it contains no bilateral routes, capacity, congestion, or route choice, and its distance and freight rates are assumptions rather than estimated parameters.

## 6. Recursive Dynamics

`prov_simulate.py` solves 2025, then advances 2026-2035 recursively. It updates population, income, GDP, exchange rates, yield and area intercepts, livestock supply, food/feed/processing parameters, and border prices using national growth rates from `2simulation.xlsm`. Provinces share growth rates but respond differently because their base levels and transport wedges differ.

The `only` province argument is a diagnostic shortcut. A subset's national pool contains only the selected provinces and must not be interpreted as a national result. Unknown province names raise an error.

## 7. Province-Nation-World Coupling

### 7.1 Alignment at 2025 and deviation linking

With `china_net=None`, the world block is advanced from its 2023 benchmark through 2024 and 2025. The 2025 world price and quantity state becomes the coupling baseline:

$$
PWM_c(t)=PWM_c^{2025}\frac{PRF_i(t)}{PRF_i(2025)},
\qquad
PWE_c(t)=PWE_c^{2025}\frac{PRF_i(t)}{PRF_i(2025)}.
$$

China's world net exports use a deviation link:

$$
NET_i^{CHN}(t)=NET_{i,world}^{CHN}(2025)
+\left[NET_{i,CASM}^{CHN}(t)-NET_{i,CASM}^{CHN}(2025)\right].
$$

CASM quantities in 10,000 tonnes are divided by 100 to obtain Mt. Paddy-rice quantity is additionally multiplied by 0.70 to obtain a milled-rice equivalent. Quantity and area conversion factors are separate; the trade link uses only the quantity factor. Sugar and sugar crops are excluded from the link.

### 7.2 Fixed-point convergence

Each year uses damped Gauss-Seidel iteration: world prices enter CASM, CASM net trade enters the world block, and world prices are cleared again. The audited implementation saves results only when both conditions hold:

1. The fixed-point relative error for all tradable world prices is below `tol`.
2. Global trade excess, evaluated with CASM and the world block at the **same PRF vector**, is below `world_tol` in maximum absolute value.

Failure to converge within the iteration limit raises `RuntimeError`. The previous implementation could save a mismatched state in which CASM used the old price vector and the world arrays used a newer one, and it could continue after exhausting the iteration limit. Both behaviours are corrected.

CASM pins the world block's China `NET`. PEATSim's internally calculated China `PRD` and `CON` then remain proxy behavioural quantities and cannot be combined with the pinned trade quantity. The result container reports linked China `PRD` and `CON` as `NaN`; China quantities must be taken from `res['nat']`. Other world regions retain their normal interpretation.

## 8. Running, Configuration, and Output

```bash
cd /root/data/CASM/casm_py
python3 -m casm_prov.run_prov
python3 -m casm_prov.run_prov_world
```

Environment variables:

| Variable | Meaning |
|---|---|
| `CASM_DIR` | National CASM data directory; `CASM_DATA_DIR` remains compatible |
| `CASM_PROV_DATA_DIR` | Directory containing the 31 provincial workbooks |
| `CASM_BASE_PY` | Override for the repository's `base/` Python code |
| `CASM_WORLD_PY` | Override for the repository's `casm_world/` Python code |

Code dependencies now default to the current repository rather than an older hard-coded checkout. Standard regional output is written under `casm_prov/output/`; three-level output is written under `casm_prov/output_world/`. The final row of a net-transfer matrix should be approximately zero, not national net imports.

## 9. Validation Requirements

Every material change should verify:

- Provincial sums of 2025 `QX`, `AC`, `QM`, `QE`, and every demand component equal their national controls.
- The provincial material-balance error and $\sum_pNRT$ are near zero for every commodity and year.
- Every free local price is strictly positive and all quantities and residuals are finite.
- The regional MCP residual is below the solver tolerance.
- The coupled model satisfies both `coupling_rel < tol` and common-state `world excess < world_tol` in every year.
- World warm-up executes in the sequence 2023 to 2024 to 2025.

Exact run times and residual values belong in test logs and release notes rather than in this report, where they would become stale.

## 10. Limitations

1. The model endogenises provincial net flows, not bilateral flows or a transport network.
2. Provincial gross international trade uses fixed accounting shares and lacks port, customs-district, and border data.
3. Most elasticities, growth rates, and household structures remain national; unitemised commodities use grain shares as a placeholder.
4. The freight wedge and single Zhengzhou hub are scenario assumptions that can oversimplify port orientation and cross-border trade.
5. The world link transmits deviations from 2025 to avoid treating two databases' absolute levels as identical; it does not establish absolute benchmark consistency.
6. China production and consumption proxies in the world block are not reportable for commodities whose net trade is pinned.
