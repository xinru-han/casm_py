"""Recursive-dynamic regional baseline: solve the pooled provincial
equilibrium for the base year and each projection year 2026-2035.

Growth is national (2SIMULATION.XLSM / ``casm.simulate.Growth``): the same
exogenous rates drive every province's calibrated base constants, exactly the
way the national BASE run advances its own constants.  Only the market solve
couples provinces (national price + national trade pool).

``run_regional`` returns everything the output layer needs:
    res_nat[name][t]  national pool aggregates (vectors over C)
    res_prov[p][name][t]  per-province vectors
    nrt[p][c][t]  net interprovincial inflow after allocating gross foreign
                  trade to provinces (sums to zero across provinces)
plus the province Data/Model objects for reporting.
"""

from __future__ import annotations

import numpy as np

from casm_prov.paths import BASE_PY, add_code_path

add_code_path(BASE_PY)

from casm.calib import Calibration            # noqa: E402
from casm.model import Model, YearParams      # noqa: E402
from casm.simulate import Growth              # noqa: E402
from casm.data import TBASE, TC               # noqa: E402

from casm_prov.prov_data import (build_province_data, national_data,  # noqa: E402
                                 CASM_DIR)
from casm_prov.prov_reader import province_files                      # noqa: E402
from casm_prov.prov_model import RegionalModel                        # noqa: E402


def _normalised_trade_weights(primary, fallback):
    """Normalise province-by-commodity weights with a deterministic fallback."""
    primary = np.asarray(primary, dtype=float)
    fallback = np.asarray(fallback, dtype=float)
    if primary.shape != fallback.shape or primary.ndim != 2:
        raise ValueError("trade-allocation arrays must have the same 2-D shape")
    if not np.isfinite(primary).all() or not np.isfinite(fallback).all():
        raise ValueError("trade-allocation arrays must be finite")
    primary = np.maximum(primary, 0.0)
    fallback = np.maximum(fallback, 0.0)
    out = np.zeros_like(primary)
    for j in range(primary.shape[1]):
        values = primary[:, j]
        if values.sum() <= 0:
            values = fallback[:, j]
        if values.sum() <= 0:
            values = np.ones(primary.shape[0])
        out[:, j] = values / values.sum()
    return out


def trade_allocation_weights(pdata, tb=TBASE):
    """Fixed provincial shares used to locate pool-level gross foreign trade.

    Base provincial import/export allocations are the primary weights.  A
    commodity with no base gross flow falls back to demand shares for imports
    and production shares for exports.  Columns always sum to one, including
    diagnostic runs containing only a subset of provinces.
    """
    if not pdata:
        raise ValueError("at least one province is required for trade allocation")
    qm = np.vstack([d.QM0[tb].to_numpy(dtype=float) for d in pdata])
    qe = np.vstack([d.QE0[tb].to_numpy(dtype=float) for d in pdata])
    qdt = np.vstack([d.QDT0[tb].to_numpy(dtype=float) for d in pdata])
    qx = np.vstack([d.QX0[tb].to_numpy(dtype=float) for d in pdata])
    return (_normalised_trade_weights(qm, qdt),
            _normalised_trade_weights(qe, qx))


def _advance_yp(prev, m, gr, H, C, t):
    """Advance one province's YearParams by the national growth rates (copy of
    the BASE.GMS 3.6 recursion in casm.simulate.run_base)."""
    def vec(sym, index):
        raw = gr.raw[sym]
        return np.array([raw.get((c, gr.sim, t), 0.0) for c in index]) / 100.0

    g_ay, g_aa = vec("AYGR0", C), vec("AAGR0", C)
    g_asm, g_asug = vec("ASMGR0", C), vec("ASUGGR0", C)
    g_ap = vec("APGR0", C)
    g_ioxw, g_iostv = vec("IOXWGR0", C), vec("IOSTVGR0", C)
    g_pwm, g_pwe = vec("PWMGR0", C), vec("PWEGR0", C)
    g_pop, g_inc = vec("POPHGR0", H), vec("INCPCGR0", H)
    g_gdp = gr.raw["GDPGR0"].get((gr.sim, t), 0.0) / 100.0
    g_exch = gr.raw["EXCHGR0"].get(("USD", gr.sim, t), 0.0) / 100.0
    afh_g = {h: np.array([gr.raw["AFHGR0"].get((c, h, gr.sim, t), 0.0)
                          for c in C]) / 100.0 for h in H}
    afe_g = np.zeros_like(prev.AFE)
    # AFE growth is (CFEED,CLVS); prev.AFE has that shape
    for i, cf in enumerate(m.d.CFEED):
        for j, cl in enumerate(m.d.CLVS):
            afe_g[i, j] = gr.raw["AFEGR0"].get((cf, cl, gr.sim, t), 0.0) / 100.0

    yp = YearParams.__new__(YearParams)
    yp.t = t
    yp.POPH = {h: prev.POPH[h] * (1 + g_pop[i]) for i, h in enumerate(H)}
    yp.INCPC = {h: prev.INCPC[h] * (1 + g_inc[i]) for i, h in enumerate(H)}
    yp.GDPT = prev.GDPT * (1 + g_gdp)
    yp.EXCH = prev.EXCH * (1 + g_exch)
    yp.AY = prev.AY * (1 + g_ay)
    yp.AA = prev.AA * (1 + g_aa)
    yp.ASM = prev.ASM * (1 + g_asm)
    yp.ASUG = prev.ASUG * (1 + g_asug)
    yp.AFH = {h: prev.AFH[h] * (1 + afh_g[h]) for h in H}
    yp.AFE = prev.AFE * (1 + afe_g)
    yp.AP = prev.AP * (1 + g_ap)
    yp.IOMEAL = {(cm, cs): io * (1 + gr.raw["IOMEALGR0"].get((cm, cs, gr.sim, t), 0.0) / 100.0)
                 for (cm, cs), io in prev.IOMEAL.items()}
    yp.IOOILSD = dict(prev.IOOILSD)
    yp.IOXS = prev.IOXS.copy()
    yp.IOXO = prev.IOXO.copy()
    yp.IOXW = prev.IOXW * (1 + g_ioxw)
    yp.IOSTV = prev.IOSTV * (1 + g_iostv)
    yp.PWE = prev.PWE * (1 + g_pwe)
    yp.PWM = prev.PWM * (1 + g_pwm)
    yp.qm_fixed_zero = np.zeros(m.n, dtype=bool)
    yp.qm_fixed_zero[m.cidx["SUGC"]] = True
    yp.qm_fixed_zero[m.cidx["SUGB"]] = True
    return yp


def run_regional(progress=None, growth_overrides=None, only=None):
    nat = national_data()
    nat_cal = Calibration(nat)
    nat_m = Model(nat, nat_cal)
    C, H = nat.C, nat.H

    if progress:
        progress("构建 31 省模型（读取平衡表 + 全国参数校准）…")
    pmods, pdata, pnames = [], [], []
    files = province_files()
    available = {name for _, name, _ in files}
    unknown = set(only or ()) - available
    if unknown:
        raise ValueError(f"unknown province name(s): {sorted(unknown)}")
    for order, name, path in files:
        if only and name not in only:
            continue
        d = build_province_data(path, name)
        cal = Calibration(d)
        m = Model(d, cal)
        pmods.append(m)
        pdata.append(d)
        pnames.append(name)
    if progress:
        progress(f"已构建 {len(pmods)} 省。开始区域均衡递归求解 …")

    rm = RegionalModel(nat_m, pmods)
    gr = Growth(str(CASM_DIR), overrides=growth_overrides)
    qm_weights, qe_weights = trade_allocation_weights(pdata)

    res_nat = {}
    res_prov = {p: {} for p in pnames}
    nrt = {p: {} for p in pnames}

    def store(t, sol, yps):
        # national pool aggregates
        for k in ("QX", "QDT", "QM", "QE", "PD", "px"):
            res_nat.setdefault(k, {})[t] = sol[k]
        # per-province quantities + net transfer
        nrt_total = np.zeros(len(C))
        for ip, (p, v, yp) in enumerate(zip(pnames, sol["per"], yps)):
            qm_p = qm_weights[ip] * sol["QM"]
            qe_p = qe_weights[ip] * sol["QE"]
            for k in ("QX", "AC", "YC", "QDF", "QDL", "QDP", "QDC", "QDO",
                      "QDW", "QDS", "STV", "QDT"):
                res_prov[p].setdefault(k, {})[t] = v[k]
            res_prov[p].setdefault("PX", {})[t] = v["PX"]
            res_prov[p].setdefault("PD", {})[t] = v["PD"]
            res_prov[p].setdefault("QM", {})[t] = qm_p
            res_prov[p].setdefault("QE", {})[t] = qe_p
            # per-capita food demand (province population)
            popall = sum(yp.POPH[h] for h in H)
            res_prov[p].setdefault("QDFPC", {})[t] = v["QDF"] / popall * 1000 * 2
            res_prov[p].setdefault("POPH", {})[t] = dict(yp.POPH)
            res_prov[p].setdefault("INCPC", {})[t] = dict(yp.INCPC)
            res_prov[p].setdefault("GDPT", {})[t] = yp.GDPT
            # Provincial material balance:
            # QX + QM + NRT = QDT + QE.  Unlike the old QDT-QX proxy, this is
            # genuine interprovincial net inflow and therefore sums to zero.
            nrt[p][t] = v["QDT"] + qe_p - v["QX"] - qm_p
            nrt_total += nrt[p][t]
        res_nat.setdefault("NRT_SUM", {})[t] = nrt_total

    # ---- base year ----------------------------------------------------------
    tb = TBASE
    yps = [YearParams(m, tb) for m in pmods]
    nat_yp = YearParams(nat_m, tb)
    px0 = nat.PX0[tb].values.copy()
    px0[~nat_m.PXFREE] = 1.0
    sol = rm.solve_year(yps, nat_yp, px0, np.zeros(nat_m.n), np.zeros(nat_m.n))
    if progress:
        progress(f"{tb}(基年): |F|={sol['resid']:.2e}")
    store(tb, sol, yps)
    prev_yps, prev_sol, prev_nat_yp = yps, sol, nat_yp

    # ---- projection loop ----------------------------------------------------
    for t in TC:
        yps = [_advance_yp(pv, m, gr, H, C, t)
               for pv, m in zip(prev_yps, pmods)]
        nat_yp = _advance_yp(prev_nat_yp, nat_m, gr, H, C, t)
        qm_fix = np.zeros(nat_m.n)
        px_start = prev_sol["px"].copy()
        px_start[~nat_m.PXFREE] = 1.0
        sol = rm.solve_year(yps, nat_yp, px_start, prev_sol["QM"],
                            prev_sol["QE"], qm_fix_vals=qm_fix)
        if progress:
            progress(f"{t}: |F|={sol['resid']:.2e}")
        store(t, sol, yps)
        prev_yps, prev_sol, prev_nat_yp = yps, sol, nat_yp

    return {"res_nat": res_nat, "res_prov": res_prov, "nrt": nrt,
            "pnames": pnames, "pdata": pdata, "pmods": pmods,
            "nat": nat, "nat_m": nat_m, "C": C, "H": H,
            "qm_weights": qm_weights, "qe_weights": qe_weights}


if __name__ == "__main__":
    import time
    t0 = time.time()
    out = run_regional(progress=lambda s: print("  ", s, "  t=%.1fs" % (time.time() - t0)))
    C = out["C"]
    idx = {c: i for i, c in enumerate(C)}
    print("\nDone in %.1fs. National pool rice trajectory (QX / QDT / net):" % (time.time() - t0))
    i = idx["RICE"]
    for t in ["2025", "2026", "2030", "2035"]:
        r = out["res_nat"]
        net = r["QM"][t][i] - r["QE"][t][i]
        print(f"  {t}: QX={r['QX'][t][i]:8.1f} QDT={r['QDT'][t][i]:8.1f} net_imp={net:+8.1f} px={r['px'][t][i]:.0f}")
