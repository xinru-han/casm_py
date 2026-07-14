# SILK-MGA Global Agriculture Partial-Equilibrium Model, Python Port — Technical Report (silk)

**Version**: 2026-07 · **Code**: `/root/data/CASM/casm_py/silk/` · **Repo**: `git@github.com:xinru-han/casm_py.git`

---

## 1. Background and Goals

SILK-MGA (SILK Model for Global Agriculture) is a GAMS-written global agricultural partial-equilibrium model: 24 regions, 31 commodities, cleared on the world market in **net-trade** form — one world price per commodity, pinned by "global exports = global imports". This project ports it **independently** to Python, following the earlier CASM Python-port methodology (a three-stage data / calibration / model layering, with the MCP reduced to a minimal-unknowns Newton solve), and moves the base year from the original GAMS 2022 forward to **2023**, with projection over **2024–2035**.

**Standalone by design** (confirmed with the user): SILK runs as an **independent model** and is **not linked with CASM**. It carries its own complete data-reading, calibration, solve, and recursive-projection pipeline, depends on `numpy` and `openpyxl`, and needs no xlrd / GAMS / LibreOffice. The original GAMS source lives under `/root/data/CASM/SILK Model/baseline/2027/`.

> **Note**: SILK is the **ancestor structure** reused by CASM-World's PEATSim world block. CASM-World's world-side block inherits the price-block formulas, trade partition, and world-clearing logic documented here; this report therefore also serves as a reference for understanding the CASM-World world side. The two coexist in this repo (this `silk/` is the standalone version; CASM-World is the linked version).

---

## 2. Coverage (24 regions × 31 commodities)

**24 regions** (including ROW): US / EU / Japan / Canada / Mexico / Brazil / Argentina / China / India / Australia / New Zealand / Korea / Russia / Pakistan / Ukraine / Thailand / Egypt / Indonesia / Iran / Malaysia / Vietnam / Turkey / Philippines + **ROW (Rest of World)**.

**31 commodities**: grains, oilseeds / vegetable oils / meals, sugar, cotton, meat, milk & dairy, biofuels. Commodities are grouped by behavioral block; the main subsets are:

| Subset | Contents (examples) | Behavior |
|---|---|---|
| `crop` | rice, wheat, maize, other coarse grains, oilseeds, cotton, sugar crops | area × yield (log-linear, partial adjustment) |
| `oilseed` → `oil/meal` | soybean etc. **crushed** into vegetable oil and meal | crush responds to crush margin MGN |
| `meat` | meats; **milk (MLK) sits in the meat set** | supply carries a **feed-cost term** feCost |
| `dairy` | butter, non-fat dry milk, etc. | production proportional to milk production |
| `sugar/scsb` | sugar (SUG) and sugar-crop inputs | sugar-crop input is behavioral demand; sugar output held at base for now |
| `fuel` | ethanol ETH, biodiesel BDI, distillers' grains DDG | held at base (calibrated constant) |
| `itrd/intrd` | traded / non-traded commodities | decides whether a world-price unknown is carried |

**Non-spatial net-trade structure**: the model tracks no bilateral flows, only per-region per-commodity net trade NET = production + opening stock − consumption − ending stock; gross exports/imports are closed by a trade partition (see §5), and the world market clears per traded commodity.

---

## 3. Correspondence to the GAMS Source

The port keeps the CASM three-stage layering, mapping file-by-file to the original GAMS:

| GAMS | Python | Content |
|---|---|---|
| `GDXXRW` + legacy `.xls` | `silk/gdxxrw.py` + `silk/xls_reader.py` | Excel / BIFF8 data reading (pure Python, no xlrd / GAMS) |
| `bench.gms` (data part) | `silk/data.py` | RAWDATA assembly, ROW world balance, base-year handling |
| `bench.gms` (parameter part) | `silk/calib.py` | price block, elasticities, trade partition, calibrated intercepts |
| `bench.gms` (model part) | `silk/model.py` | MCP system and world-price solver |
| `future/futuresec.gms` | `silk/simulate.py` | 2024–2035 recursive-projection loop |
| — | `silk/run_baseline.py` | solve baseline + emit CSV + benchmark check (top-level driver) |

**Calibration mapping to GAMS**: `calib.py` recomputes the processed elasticities (with `(1−λ)` partial-adjustment scaling), the base-year price block (`PRF0/PRFC0/PIM0/PEX0/PDOM0/PCN0/PFE0/PPR0`), the trade-partition indicator sets, and the supply-side multiplicative intercepts; the crush / dairy / demand / biofuel / stock intercepts are completed in the `model.py` build step (`_calibrate_intercepts`), so that "base prices + previous-year lag → reproduce base-year quantities exactly" (mirroring the GAMS `*BASEEQ` calibration identities, e.g. `ESTBASEEQ`).

**Partial-adjustment speeds** (`calib.py`, matching GAMS λ): crops / crush / dairy `LAM_CROP=0.10`, meat and milk supply `LAM_MEAT=0.25`, yield `LAM_YLD=0.10`, milk demand `LAM_MLKP=0.20`, stock price elasticity `ESTELA=−0.10`.

---

## 4. Pure-Python Legacy `.xls` Reader (Key Engineering Win)

SILK's **elasticity / price / policy** data ship only as legacy `.xls` (OLE2 / BIFF8 binary format), and this environment has neither `xlrd` nor LibreOffice / GAMS to convert them. So the project carries `xls_reader.py` — a pure-Python legacy-`.xls` reader:

- **OLE2 compound-document container parsing**: reads the header, the FAT / mini-FAT / DIFAT sector chains, and directory entries, then extracts the named stream (`Workbook` / `Book`); large streams follow the FAT, small ones the mini-FAT.
- **BIFF8 record-stream parsing**: recognises `BOF/EOF` (substream boundaries), `BOUNDSHEET` (sheet directory), and cell records `NUMBER / RK / MULRK / LABEL / LABELSST / FORMULA` (including numeric results and the cached-string `STRING` follow-on record).
- **Shared-string table (SST) + `CONTINUE` cross-record splicing**: the SST may spill across multiple `CONTINUE` records, and a single string's character payload may break at a segment boundary where the next segment re-declares wide/narrow with a fresh 1-byte flag; `_SegReader` / `_parse_sst` handle these boundaries precisely.
- **RK value decoding**: handles both integer and float encodings plus the `×1/100` scaling bit.

For interface parity, `_BiffSheet` exposes the same `get(row, col)` (1-indexed) / `cells / max_row / max_col` as the openpyxl-backed `Sheet`, so **the one `load_symbols` machinery treats `.xls` and `.xlsx` alike** — `gdxxrw.py` picks the reader backend by file extension automatically.

**Result**: all data files load successfully — `0model`, `elasticityPolicyPrice.xls`, `bioElasticities`, `fueConv`, `sugConv`, `Macrodata`, `TariffCuts`, `transfact.xls`, `magic*.xls`, `USApolicies.xls`. This is the key enabler for running SILK end-to-end in pure Python, free of the GAMS ecosystem.

---

## 5. Solution Method (World-Price System)

**Reduced to a world-price system** (isomorphic to the CASM port): the only globally-coupled unknowns are the **world prices** `PRF(i)` of traded commodities (~26), rather than a large MCP over every region-variable.

Given `PRF`, everything follows **forward in closed form**:

1. **Price block** (`_prices`, trade shares θ fixed at base):
   - local-currency world price `PRFC = PRF · rxch`;
   - import parity `PIM = (1 + Tm + Z0·Tm2)·PRFC + TRANS + TSMARKUP`;
   - export price `PEX = PRFC`;
   - domestic price `PDOM = θ·PEX + (1−θ)·PIM` (non-traded: `PDOM = PRFC`);
   - consumer price `PCN = (1 + Tc)·PDOM`, feed price `PFE = PCN + FEEDPRFAC·(PRFC − PCN)`, producer price `PPR = PDOM + TW0`.
2. **Supply/demand quantities** (`_quantities`): crop area × yield, meat / milk supply (with feed cost), oilseed crush → oil / meal, dairy, food demand (with GDP elasticity), the full `FEDELA(meat,feed,feedj,r)` feed cross-price matrix, other use, stocks and consumption, hence net trade `NET`.
3. **Gross-trade closure** (`_trade`): the four-way partition uses the closed-form max rules implied by GAMS `NETERR` complementarity when a gross flow reaches zero, preserving `EXP−IMP=NET` exactly.
4. **World clearing**: for each traded i, `Σ_r EXP(i,r) − Σ_r IMP(i,r) = 0`, complementary to `PRF(i)`.

This square system is solved on `PRF` by **damped Newton**: numerical Jacobian, linear solve/least-squares fallback, 50% relative-step cap, price floor, and up to 16 backtracking trials. Gross-flow complementarity is eliminated analytically through `NETERR=max(...)`. Non-finite evaluations, line-search failure, and iteration exhaustion raise, so an unconverged year is never passed into recursion.

**Key model quirks / conventions**:
- **units ÷1000**: world prices and quotas are divided by 1000, matching GAMS;
- **partial adjustment, not perpetual growth extrapolation**: intercepts make the 2022 lag and base prices reproduce 2023; later lagged levels create decaying persistence rather than mechanically repeating the full 2022→2023 growth rate;
- **milk (MLK) ∈ meat set**, with the milk price hard-coded as `0.9·(butter/21.80 + ndm/10.59)`, deriving `FMK = MLK/0.9` and `ODA = MLK·5/0.9`;
- **feCost uses base-year feed quantity**: the meat-supply feed-cost term weights base `FEES0` by the current feed price;
- **ROW is an ordinary region**: after world rebalancing, ROW is solved on equal footing with the other 23 regions;
- **stock recursion**: base opening stock and 2022 ending stock differ by at most `8.88e-16`; projections use the prior solved ending stock as both current opening stock and stock-equation lag.

---

## 6. Validation

**2023 benchmark reproduction**: maximum quantity deviation is **1.14e-13**, world-clearing error **4.26e-14**, and gross-trade identity error **6.22e-15**.

**Recursive projection 2024–2035**: every year converges in **4–5 iterations**; maximum world-clearing residual is **6.87e-9**, annual `EXP−IMP=NET` error stays below **7.11e-15**, all arrays are finite, and gross trade is nonnegative. China's mechanical baseline moves soybean net imports from 111.93 to 115.62 Mt, maize net imports from 27.12 to 17.81 Mt, and pork net imports from 1.84 to 11.02 Mt. These are calibrated-model results, not an externally validated forecast.

---

## 7. Simplifications to Revisit (for richer projections)

The following are already exact under benchmark reproduction, but can be made more behavioral for policy-oriented, richer projections:

- **Biofuel (ETH / BDI / DDG) and sugar (SUG) production, and OTO (byproduct oil), are held at base** (calibrated constants, not yet price-responsive). The core grains / oilseeds / oil-meal / meat / dairy / crush blocks are **fully behavioral**.
- **Target-price wedges `TW0 = 0`**: the baseline benchmark carries no target-price support wedge; wiring it in via `PPR = PDOM + TW0` lets the model carry producer-support policy.
- **TRQ regimes**: benchmark fractional `Z0` values match GAMS, but projection-period `Z0` remains fixed instead of switching endogenously with imports.

---

## 8. File Manifest

| File | Content |
|---|---|
| `silk/xls_reader.py` | Pure-Python legacy `.xls` (OLE2 + BIFF8) reader: compound-document container, record stream, SST/CONTINUE, RK decoding |
| `silk/gdxxrw.py` | GDXXRW-style symbol loading: unifies `.xls`/`.xlsx` by extension, `load_symbols` extracts parameter tables |
| `silk/data.py` | Data layer: RAWDATA assembly, ROW world balance, base (2023) / prev (2022) handling, sets and indices |
| `silk/calib.py` | Calibration layer: processed elasticities (with 1−λ scaling), base price block, trade partition, supply-side intercepts |
| `silk/model.py` | Model layer: price block, all supply/demand quantities, trade closure, intercept completion, world-price Newton solve, `benchmark()` |
| `silk/simulate.py` | Projection layer: 2024–2035 recursion (per-year `set_year` + lag update + `solve_world`) + China trajectory summary |
| `silk/run_baseline.py` | Top-level driver: solve baseline, emit long-form CSV and benchmark-reproduction check |
| `silk/__init__.py` | Package marker |
| `README.md` | Usage notes and quickstart |
| `docs/TECHNICAL_REPORT.zh.md` / `.en.md` | This technical report (Chinese / English) |

**Run**:

```bash
python3 run_baseline.py        # solve baseline 2024–2035, emit CSV + benchmark check
python3 -m silk.model          # verify 2023 benchmark reproduction only
python3 -m silk.simulate       # recursive projection + China trajectory summary
```

Depends on `numpy` and `openpyxl`. The SILK data directory defaults to `/root/data/CASM/SILK Model/baseline/2027`, overridable via `SILK_DIR`.

**Related modules**: `base/` (CASM Python baseline, source of the port methodology) · CASM-World (the China + world linked version reusing the SILK structure; this `silk/` is the standalone version)
