"""Recursive-dynamic regional baseline: solve the pooled provincial
equilibrium for the base year and each projection year 2026-2035.

Growth is national (2SIMULATION.XLSM / ``casm.simulate.Growth``): the same
exogenous rates drive every province's calibrated base constants, exactly the
way the national BASE run advances its own constants.  Only the market solve
couples provinces (national price + national trade pool).

``run_regional`` returns everything the output layer needs:
    res_nat[name][t]  national pool aggregates (vectors over C)
    res_prov[p][name][t]  per-province vectors
    nrt[p][c][t]  net interprovincial transfer (QDT_p - QX_p)
plus the province Data/Model objects for reporting.
"""

from __future__ import annotations

import sys
import numpy as np

CASM_PY = "/root/data/CASM/casm_python"
if CASM_PY not in sys.path:
    sys.path.insert(0, CASM_PY)

from casm.calib import Calibration            # noqa: E402
from casm.model import Model, YearParams      # noqa: E402
from casm.simulate import Growth              # noqa: E402
from casm.data import TBASE, TC               # noqa: E402

from casm_prov.prov_data import (build_province_data, national_data,  # noqa: E402
                                 CASM_DIR)
from casm_prov.prov_reader import province_files                      # noqa: E402
from casm_prov.prov_model import RegionalModel                        # noqa: E402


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
    for order, name, path in province_files():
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
    gr = Growth(CASM_DIR, overrides=growth_overrides)

    res_nat = {}
    res_prov = {p: {} for p in pnames}
    nrt = {p: {} for p in pnames}

    def store(t, sol, yps):
        # national pool aggregates
        for k in ("QX", "QDT", "QM", "QE", "PD", "px"):
            res_nat.setdefault(k, {})[t] = sol[k]
        # per-province quantities + net transfer
        for p, v, yp in zip(pnames, sol["per"], yps):
            for k in ("QX", "AC", "YC", "QDF", "QDL", "QDP", "QDC", "QDO",
                      "QDW", "QDS", "STV", "QDT"):
                res_prov[p].setdefault(k, {})[t] = v[k]
            res_prov[p].setdefault("PX", {})[t] = sol["px"]
            res_prov[p].setdefault("PD", {})[t] = sol["PD"]
            # per-capita food demand (province population)
            popall = sum(yp.POPH[h] for h in H)
            res_prov[p].setdefault("QDFPC", {})[t] = v["QDF"] / popall * 1000 * 2
            res_prov[p].setdefault("POPH", {})[t] = dict(yp.POPH)
            res_prov[p].setdefault("INCPC", {})[t] = dict(yp.INCPC)
            res_prov[p].setdefault("GDPT", {})[t] = yp.GDPT
            nrt[p][t] = v["QDT"] - v["QX"]           # endogenous net inflow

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
            "nat": nat, "nat_m": nat_m, "C": C, "H": H}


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
