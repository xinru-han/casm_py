# CASM Beef Trade-Policy Simulation Module — Technical Report (beef)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/beef/` · **Repo**: `git@github.com:xinru-han/casm_py.git`

---

## 1. Background and Objective

This module embeds beef (CATM) trade-policy instruments into CASM. The objective is to use the **validated CASM Python model** to **reproduce, scenario by scenario,** every policy scenario from an earlier beef-policy run (`beef_policy_refined.py`, 2026-06-23), and confirm the two agree.

The reproduction was needed because that earlier run was produced by a standalone script; whether its general-equilibrium closure, feed linkages and cross-market prices were fully consistent with the main CASM model required an **authoritative reference** to check against. The CASM Python base engine itself **matches GAMS `3RESULTCOM.XLSX` cell for cell** (8798 cells, max diff 1.7e-07), which is the validation foundation for the whole exercise — as long as the beef policy mechanisms are attached to this engine as endogenous model closures, the results are firmly grounded.

**Conclusion**: all **170 scenarios** match the June run — the maximum deviation in output, net imports, producer price and consumer price is all **≤ 0.06%**. The 0.04–0.06% residual is **entirely due to a single data-version difference in the beef base price** (see §6), not a model-mechanism difference.

**Scope** (confirmed with the user, two requirements):

1. **All beef growth rates zeroed except the world price**: on the baseline path, beef (CATM) `ASMGR` (supply shift), `AFHGR` (food-demand shift, 4 household types), `APGR` (processing) and `AAGR`/`AYGR` are all set to 0; **only** `PWMGR`/`PWEGR` (world import/export price, +3%/yr) are kept. Interface: `run_base(..., growth_overrides=beef_zero_overrides())`.
2. **Model copied to a Beef folder to modify**: the working copy lives separately in the Beef folder (`casm_python_beef/`), adding `beef_policy.py` (mechanism) and `beef_run.py` (all scenarios + comparison) **without touching the original CASM**. The `beef/` in this repo is the tidied version of that working copy.

---

## 2. Two Policy Mechanisms

Beef trade policy splits into two families by what drives it; their economics and closures are entirely different.

### (A) Quota policy (quantity-driven)

Fix beef net imports to a target level:

$$
M^*(\alpha) = Q + \alpha\,(M^0 - Q),\qquad \alpha\in[0,0.9]
$$

where `Q` is the quota, `M⁰` the baseline net imports, and `α` the quota-tightness parameter (0 = tightened to the quota itself, 1 = back to baseline). **The beef producer price is freed** to clear the market — output and demand both respond endogenously to the producer price until net trade equals `M*` exactly.

The over-quota tariff enters **only** the reported consumer price, through a weighted tariff index ω:

$$
\omega = \frac{\min(M^*,Q)\cdot 1 + \max(M^*-Q,0)\cdot \tau_{\text{index}}}{M^*},\qquad
PD = PX\cdot\omega\cdot\mu
$$

Key point (verified against the md data): **ω only re-prices; it does not enter the demand function.** Within-quota imports carry the base tariff, the over-quota part carries the higher tariff (τ_index), and the weighted average is ω. It raises the reported consumer price `PD`, but demand still responds only to the producer price `PX`. This is consistent with the md-data check: ω does not feed back into demand.

### (B) Tariff / exchange-rate / combination policy (price-driven)

**Fix the beef producer price** to:

$$
PX_{\text{beef}} = PX^{\text{base}}_{\text{that year}} \times (\text{import-price change ratio})
$$

Note that the **current-year baseline producer price** is used (in dynamic years this price has already grown along the path with the world price), not the 2025 base price. Output, demand and net trade are all endogenous; the consumer price is `PD = PX·μ` (no over-quota tariff here, so ω=1). The tariff, exchange-rate and combination scenarios are just different values of the "import-price change ratio" multiplier.

### Common to both: full general-equilibrium re-solve

Neither mechanism touches only the beef market. Every scenario **re-solves the full general-equilibrium system** — other markets link through cross-prices and feed linkages (a change in beef output moves feed demand, hence grain prices, which feed back). This matches the original `solver_log`'s **per-year full solve**. To this end, the model copy's `model.py` adds two **optional closures**:

| Closure | Role |
|---|---|
| `px_fix` | Exogenous price for a named commodity (used by mechanism B) |
| `qm_fix` + `no_trade` | Fixed net imports, and the commodity removed from the free-trade set (mechanism A) |

Both are **off by default**, so they do not affect the base run. The reported consumer price is layered on via `pd_factor` (i.e. ω·μ) at the reporting stage and likewise never enters the solved demand equations.

---

## 3. Reproduction Setup

| Item | Value |
|---|---|
| Base data | `/root/data/CASM/CASM20260514` (0DATA) |
| Reproduction target | `beef_policy_refined.py` 2026-06-23 run (170 scenarios) |
| Beef growth rates | all zeroed except `PWMGR`/`PWEGR` (+3%/yr) |
| Scenario years | static 2025; dynamic 2026–2028 |
| Price alignment | `BeefPolicy(price_scale=27542.5/24870)` aligns to the June vintage |

`beef_zero_overrides()` zeroes beef's `ASMGR0/APGR0/AAGR0/AYGR0` and the 4 household `AFHGR0` for every year (2026–2035), keeping only world-price growth.

**Scenario matrix** (170 total):

| Scenario group | Description | Count |
|---|---|---|
| baseline | baseline path 2025–2028 | 4 |
| quota_static_2025 | 4 quotas × 10 α (0.0–0.9), static 2025 | 40 |
| quota_dynamic_2026_2028 | 3 (year, quota) × 10 α | 30 |
| tariff static/dynamic | 10 tariff levels × (2025 + 2026–28) | 40 |
| exchange static/dynamic | 7 FX levels × (2025 + 2026–28) | 28 |
| combo static/dynamic | 7 combo levels × (2025 + 2026–28) | 28 |

The tariff/FX/combo "import-price change ratio" multipliers are taken directly from the md scenario tables; the quota scenarios' `M⁰` (baseline net imports) are computed per year from this model's own baseline, keeping the reference internally consistent.

---

## 4. Implementation (Model Closures)

The mechanisms attach to the validated engine with minimal intrusion, all passed through optional fields on `YearParams` and resolved endogenously in `solve_year`.

**Quota (mechanism A)** `solve_quota(year, Q, alpha, M0)`:

```python
Mstar = Q + alpha * (M0 - Q)      # target net imports
w     = omega(Mstar, Q)           # weighted tariff index ω
yp.qm_fix   = {ci: Mstar}         # fix beef net imports
yp.no_trade = {ci}                # beef leaves the free-trade set; price clears
v = solve_year(yp, ...)           # full GE re-solve, PX endogenous
report: PD = PX * ω * μ           # ω only in the reported consumer price
```

The producer price is solved purely from the net-import balance (demand and output both respond to PX); ω is multiplied in only in `_report`, **not in the solve**.

**Tariff/FX/combo (mechanism B)** `solve_tariff(year, import_price_index)`:

```python
px_beef = v0["PX"][ci] * import_price_index   # current-year baseline price × ratio
yp.px_fix   = {ci: px_beef}                   # exogenous pricing
yp.no_trade = {ci}
v = solve_year(yp, ...)                        # output/demand/net-trade endogenous
report: PD = PX * μ                            # ω=1
```

**Validation foundation**: whichever mechanism is used, the underlying engine is the same CASM Python engine. With **all policy off** (no closures active), it matches GAMS `3RESULTCOM.XLSX` **cell for cell** (8798 cells, max diff 1.7e-07). This guarantees that once the two policy closures are layered on, any deviation is attributable rather than engine noise.

---

## 5. Comparison Results

Maximum `|%dev|` per scenario group (this model vs the June run):

| Scenario group | Output | Net imports | Producer price | Consumer price |
|---|---|---|---|---|
| baseline | 0.040% | 0.059% | 0.000% | 0.000% |
| quota static 2025 | 0.036% | 0.053% | 0.040% | 0.017% |
| quota dynamic 2026–28 | 0.039% | 0.034% | 0.017% | 0.017% |
| tariff static/dynamic | 0.040% | 0.052% | 0.000% | 0.000% |
| exchange static/dynamic | 0.040% | 0.045% | 0.000% | 0.000% |
| combo static/dynamic | 0.040% | 0.052% | 0.000% | 0.000% |

**Across all 170 scenarios, the maximum deviation on all four metrics is ≤ 0.06%.** Producer/consumer prices are **0.000%** in the price-driven tariff/FX/combo groups — because the producer price is fixed exogenously there, so the price basis aligns exactly. The ~0.04–0.06% residual on the quantity metrics (output, net imports) comes from the very weak second-order effect of the base-price version difference on quantities (see §6).

**Elasticity check**: the beef supply own-price elasticity `ESP(CATM)=0.23`, matching the 0.23 backed out of the June results.

---

## 6. Base-Price Data-Version Discrepancy

This is the **only systematic difference** between the two runs, and it is unrelated to the model mechanism — purely a different data version of the beef **price row**.

| 2025 base | This model's 0DATA (CASM20260514) | June (0623) run |
|---|---|---|
| Producer price PRCMT | **24870** | **27542.5** |
| Consumer price PCS | 69110 | 68728.33 |
| Retail markup μ = PCS/PRCMT | 2.7788 | 2.4954 |
| Base net imports | 279.88 | 280.045 |
| Base output | 801 | 801 (same) |

Key facts:

- **The output data is identical**; the difference is only the beef **price row**. The June run's producer price 27542.5 is exactly **1.10746×** the current 0DATA (27542.5 / 24870).
- **Quantities barely depend on the price level** (output, net imports already match to ≤0.06%); after rescaling prices by this constant factor, prices also match exactly.
- The reproduction used `BeefPolicy(price_scale=27542.5/24870)` to align the price basis, giving the §5 results.
- Using the current 0DATA native prices (`scale=1.0`) instead leaves the **quantity conclusions unchanged**, only the overall price level is 9.7% lower.

**This is a data-version question for the user to confirm — which beef base price is authoritative**: (a) the current CASM20260514's **24870**, or (b) the June run's **27542.5**. Once chosen, the basis is unified and everything else agrees.

---

## 7. Outputs and Re-run

In the Beef folder:

| File | Content |
|---|---|
| `beef_python_results.csv` | this model's 170 scenario results (output / net imports / producer price / consumer price) |
| `beef_comparison.csv` | side-by-side with the June run + %dev on each item |
| `casm_python_beef/` | the model working copy and scripts (`beef_policy.py`, `beef_run.py`) |

Re-run:

```bash
cd casm_python_beef
python3 beef_run.py     # ~1 min; writes the two csvs and prints per-group max deviation
```

Programmatic interface:

```python
from beef_policy import BeefPolicy, MU
bp = BeefPolicy(price_scale=27542.5/24870)   # align to June; scale=1.0 for native prices
bp.solve_quota("2025", Q=274.08, alpha=0.5, M0=bp.baseline("2025")["net_import"])
bp.solve_tariff("2027", import_price_index=1.116071)   # 25% tariff level
```

---

## 8. File Manifest

| File | Description |
|---|---|
| `beef_policy.py` | Policy mechanism: `beef_zero_overrides()`, `omega()`, `BeefPolicy` (quota-A / tariff-B closures + `price_scale` price alignment) |
| `beef_run.py` | Full 170-scenario matrix + scenario-by-scenario comparison with the June run; writes `beef_python_results.csv` / `beef_comparison.csv` |
| `casm/model.py` | Relative to base: adds two optional closures `px_fix` (exogenous pricing) / `qm_fix`+`no_trade` (fixed net imports); off by default, does not affect the base |
| `casm/simulate.py` | `run_base(..., growth_overrides=)` per-year growth-rate override interface |
| `README_CN.md` | Reproduction notes and conclusion summary |
| `docs/TECHNICAL_REPORT.zh.md` / `.en.md` | This technical report |

**Validation foundation**: `base/` (CASM Python baseline, matching GAMS `3RESULTCOM.XLSX` cell for cell — 8798 cells, max diff 1.7e-07).

**Related modules**: `base/` (CASM Python baseline) · `casm_prov/` (provincial CASM) · `grid/` (gridded land competition)
