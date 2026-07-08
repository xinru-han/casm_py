"""Three-level integrated model: PROVINCE ↔ CHINA ↔ WORLD, fully endogenous
prices.

Couples two solvers that each reproduce the shared 2023 base:

* the **world** block (`casm_world/cw`, PEATSim structure) clears world prices
  ``PRF(i)`` by global net-trade balance;
* the **regional CASM** block (`casm_prov`) clears one national price per
  commodity and the 31-province equilibrium, with each province's net
  interprovincial transfer endogenous.

Linkage (the "CASM↔世界价格迭代联立" the world README reserved):

  world → China   for every linked commodity, China's border world price in
                  CASM is  PWM0·(PRF_i(t)/PRF_i(2023))  (ratio around the base,
                  so no absolute-unit reconciliation is needed); this REPLACES
                  the exogenous PWMGR0 growth.
  China → world   China's net trade in the world market is the CASM regional
                  aggregate  Σ_c factor·(QE_c−QM_c)/100  (万t→Mt, rice paddy
                  ×0.70), OVERRIDING PEATSim's China proxy in world clearing.

Each projection year runs a damped Gauss–Seidel between the two until the
linked world prices stop moving.  Prices are therefore fully endogenous:
world prices from global clearing, China's national price from CASM given the
world prices, province behaviour from the single national price.
"""

from __future__ import annotations

import os
import sys
import warnings

import numpy as np

warnings.filterwarnings("ignore")

CASM_PY = "/root/data/CASM/casm_python"
CASM_WORLD = "/root/data/CASM/casm_world"
for p in (CASM_PY, CASM_WORLD, "/root/data/CASM"):
    if p not in sys.path:
        sys.path.insert(0, p)

from casm.calib import Calibration               # noqa: E402
from casm.model import Model, YearParams         # noqa: E402
from casm.simulate import Growth                 # noqa: E402
from casm.data import TBASE, TC                   # noqa: E402

from casm_prov.prov_data import (build_province_data, national_data,  # noqa: E402
                                 CASM_DIR)
from casm_prov.prov_reader import province_files                      # noqa: E402
from casm_prov.prov_model import RegionalModel                        # noqa: E402
from casm_prov.prov_simulate import _advance_yp                       # noqa: E402

from cw.data import Data as WorldData, CASM_MAP  # noqa: E402
from cw.calib import Calibration as WorldCalib   # noqa: E402
from cw.model import Model as WorldModel         # noqa: E402
from cw.simulate import _lag_from                # noqa: E402

WORLD_YEARS = [str(y) for y in range(2024, 2036)]   # world runs 2024..2035


class _WorldChina(WorldModel):
    """World model whose China net trade can be pinned exogenously (from CASM)
    for the linked commodities; all other regions/commodities stay behavioral.
    """

    china_net = None          # {world_i: net_export_Mt} or None
    chn = None

    def forward(self, PRF, lag=None):
        if lag is None:
            lag = dict(AHV=self.AHVlag, YLD=self.YLDlag, PRD=self.PRDlag,
                       CRU=self.CRUlag, CON=self.CONlag)
        pr = self._prices(PRF)
        v = self._quantities(pr, lag, self.inter)
        v.update(pr)
        v["PRF"] = PRF
        if self.china_net is not None and self.chn is not None:
            for i, net in self.china_net.items():
                v["NET"][i, self.chn] = net       # pin China's net export
        EXP, IMP = self._trade(v, pr)
        v["EXP"], v["IMP"] = EXP, IMP
        v["excess"] = EXP.sum(axis=1) - IMP.sum(axis=1)
        return v


class Integrated:
    def __init__(self, only=None, progress=None):
        self.progress = progress or (lambda s: None)
        self._build_regional(only)
        self._build_world()
        self._build_link()

    def _log(self, s):
        self.progress(s)

    # ---- regional CASM (China + 31 provinces) -----------------------------
    def _build_regional(self, only):
        self._log("构建全国+31省 CASM 区域模型 …")
        self.nat = national_data()
        self.nat_cal = Calibration(self.nat)
        self.nat_m = Model(self.nat, self.nat_cal)
        self.C = self.nat.C
        self.H = self.nat.H
        self.idxC = {c: i for i, c in enumerate(self.C)}
        self.pmods, self.pnames = [], []
        for order, name, path in province_files():
            if only and name not in only:
                continue
            d = build_province_data(path, name)
            self.pmods.append(Model(d, Calibration(d)))
            self.pnames.append(name)
        self.rm = RegionalModel(self.nat_m, self.pmods)
        self.gr = Growth(CASM_DIR)
        # base world border prices faced by China (ratio reference)
        self.PWM0 = self.nat_cal.PWM[TBASE].values.copy()
        self.PWE0 = self.nat_cal.PWE[TBASE].values.copy()

    # ---- world (PEATSim) block --------------------------------------------
    def _build_world(self):
        self._log("构建世界(PEATSim)模型 …")
        self.wd = WorldData()
        self.wc = WorldCalib(self.wd)
        self.wm = _WorldChina(self.wd, self.wc)
        self.wm.chn = self.wd.ri["CHN"]
        self.PRF0 = self.wc.PRF0.copy()

    # ---- CASM<->world commodity linkage -----------------------------------
    # sugar & biofuels are intentionally NOT linked to the world block: the
    # PEATSim sugar/biofuel supply is held at base (inelastic) so its world
    # price is unreliable, and the user excluded them from this model.
    EXCLUDE_LINK = {"SUGA", "SUGC", "SUGB"}

    def _build_link(self):
        """linked[world_i] = [(casm_c_index, factor), ...]; and the reverse
        map casm_c -> (world_i, factor) for the price transmission."""
        self.linked = {}          # world i -> list of (casm idx, factor)
        self.c2world = {}         # casm idx -> (world i, factor)
        for ccode, (wcode, fac) in CASM_MAP.items():
            if ccode in self.EXCLUDE_LINK:
                continue
            if ccode not in self.idxC or wcode not in self.wd.ii:
                continue
            ci = self.idxC[ccode]
            wi = self.wd.ii[wcode]
            self.linked.setdefault(wi, []).append((ci, fac))
            self.c2world[ci] = (wi, fac)
        self.linked_world_i = sorted(self.linked)

    # ---- world prices -> CASM border prices (ratio around base) -----------
    def _apply_world_prices(self, nat_yp, PRF):
        for ci, (wi, fac) in self.c2world.items():
            ratio = PRF[wi] / self.PRF0[wi] if self.PRF0[wi] > 0 else 1.0
            nat_yp.PWM[ci] = self.PWM0[ci] * ratio
            nat_yp.PWE[ci] = self.PWE0[ci] * ratio

    # ---- CASM China net export in world units (Mt), by world commodity ----
    def _reg_net(self, sol):
        qm, qe = sol["QM"], sol["QE"]
        net = {}
        for wi, members in self.linked.items():
            net[wi] = sum(fac * (qe[ci] - qm[ci]) / 100.0    # 万t->Mt net export
                          for ci, fac in members)
        return net

    def _china_net_to_world(self, sol):
        """Deviation linking: both blocks reproduce their own 2023 base, so we
        add the CASM regional net-trade *change* on top of the world model's
        own base China net.  At the base year the change is zero, so the world
        block still clears exactly."""
        now = self._reg_net(sol)
        return {wi: self.base_world_net[wi] + (now[wi] - self.base_reg_net[wi])
                for wi in self.linked}

    # ---- run --------------------------------------------------------------
    def run(self, outer_iters=10, damp=0.4, tol=5e-4):
        # damp = weight on the freshly-cleared world price; the rest stays on
        # the previous outer value.  China is the dominant importer of the
        # thinnest world markets (esp. soybean), so heavy damping (<=0.4) is
        # needed to keep the province↔nation↔world Gauss–Seidel stable.
        C, H = self.C, self.H
        rm, nat_m = self.rm, self.nat_m

        res = {"world": {}, "nat": {}, "prov": {p: {} for p in self.pnames},
               "nrt": {p: {} for p in self.pnames}, "PRF": {}}

        # ---- base year (2023): both blocks at base, consistency check ------
        tb = TBASE
        yps = [YearParams(m, tb) for m in self.pmods]
        nat_yp = YearParams(nat_m, tb)
        self._apply_world_prices(nat_yp, self.PRF0)             # ratio = 1
        px0 = self.nat.PX0[tb].values.copy()
        px0[~nat_m.PXFREE] = 1.0
        sol = rm.solve_year(yps, nat_yp, px0, np.zeros(nat_m.n), np.zeros(nat_m.n))
        # base references for deviation linking (each block at its own base)
        self.wm.china_net = None
        wv0 = self.wm.forward(self.PRF0)
        self.base_world_net = {wi: wv0["NET"][wi, self.wm.chn]
                               for wi in self.linked}
        self.base_reg_net = self._reg_net(sol)
        # now the linked override equals the world base -> world still clears
        self.wm.china_net = self._china_net_to_world(sol)
        wv = self.wm.forward(self.PRF0)
        self._log(f"{tb}(基年): CASM |F|={sol['resid']:.1e}  "
                  f"世界|excess|={np.max(np.abs(wv['excess'][self.wm.traded_i])):.1e}")
        self._store(res, tb, sol, wv, yps, nat_yp)
        prev = dict(yps=yps, nat_yp=nat_yp, sol=sol, PRF=self.PRF0.copy(),
                    wlag=_lag_from(wv, self.wm))

        # ---- projection years --------------------------------------------
        for t in TC:
            yps = [_advance_yp(pv, m, self.gr, H, C, t)
                   for pv, m in zip(prev["yps"], self.pmods)]
            nat_yp = _advance_yp(prev["nat_yp"], nat_m, self.gr, H, C, t)
            self.wm.set_year(t)
            PRF = prev["PRF"].copy()
            px_start = prev["sol"]["px"].copy()
            px_start[~nat_m.PXFREE] = 1.0

            for k in range(outer_iters):
                # (a) world prices -> CASM; solve China+provinces
                self._apply_world_prices(nat_yp, PRF)
                sol = rm.solve_year(yps, nat_yp, px_start,
                                    prev["sol"]["QM"], prev["sol"]["QE"])
                # (b) China net trade -> world; clear world prices
                self.wm.china_net = self._china_net_to_world(sol)
                wv = self.wm.solve_world(PRF0=PRF, lag=prev["wlag"])
                PRF_new = wv["PRF"]
                # convergence on linked world prices
                li = self.linked_world_i
                rel = np.max(np.abs((PRF_new[li] - PRF[li])
                                    / np.maximum(PRF[li], 1e-9)))
                PRF = (1 - damp) * PRF + damp * PRF_new
                px_start = sol["px"].copy()
                px_start[~nat_m.PXFREE] = 1.0
                if rel < tol:
                    break
            self._log(f"{t}: 外层{k+1}次  ΔP={rel:.1e}  CASM|F|={sol['resid']:.1e}  "
                      f"世界|excess|={wv['resid']:.1e}")
            self._store(res, t, sol, wv, yps, nat_yp)
            prev = dict(yps=yps, nat_yp=nat_yp, sol=sol, PRF=PRF.copy(),
                        wlag=_lag_from(wv, self.wm))
        return res

    def _store(self, res, t, sol, wv, yps, nat_yp):
        res["PRF"][t] = wv["PRF"].copy()
        res["world"][t] = {"PRF": wv["PRF"], "EXP": wv["EXP"], "IMP": wv["IMP"],
                           "PRD": wv["PRD"], "CON": wv["CON"]}
        res["nat"][t] = {k: sol[k] for k in ("QX", "QDT", "QM", "QE", "px", "PD")}
        for p, v in zip(self.pnames, sol["per"]):
            for k in ("QX", "AC", "YC", "QDF", "QDL", "QDP", "QDC", "QDO", "QDT"):
                res["prov"][p].setdefault(k, {})[t] = v[k]
            res["nrt"][p][t] = v["QDT"] - v["QX"]


if __name__ == "__main__":
    import time
    t0 = time.time()
    only = None
    integ = Integrated(only=only,
                       progress=lambda s: print("  ", s, " t=%.0fs" % (time.time() - t0)))
    res = integ.run()
    C = integ.C
    idx = integ.idxC
    inv_w = {v: k for k, v in integ.wd.ii.items()}
    print("\n=== 联立结果:世界价格(内生) 与 中国净进口 ===")
    for ccode in ["RICE", "WHEA", "MAIZ", "SOYS"]:
        ci = idx[ccode]
        wi, fac = integ.c2world[ci]
        row = []
        for t in ["2025", "2030", "2035"]:
            prf = res["PRF"][t][wi]
            net = res["nat"][t]["QM"][ci] - res["nat"][t]["QE"][ci]
            row.append(f"{t}:PRF={prf:.0f} 净进口={net:+.0f}万t")
        print(f"  {ccode}({inv_w[wi]}): " + "  ".join(row))
    print("total %.0fs" % (time.time() - t0))
