"""Three-level integrated model: PROVINCE ↔ CHINA ↔ WORLD, fully endogenous
prices.

Couples two solvers on an aligned 2025 computational base:

* the **world** block (`casm_world/cw`, PEATSim structure) clears world prices
  ``PRF(i)`` by global net-trade balance;
* the **regional CASM** block (`casm_prov`) clears one national price per
  commodity and the 31-province equilibrium, with each province's net
  interprovincial transfer endogenous.

Linkage (the "CASM↔世界价格迭代联立" the world README reserved):

  world → China   for every linked commodity, China's border world price in
                  CASM is  PWM0·(PRF_i(t)/PRF_i(2025))  (ratio around the base,
                  so no absolute-unit reconciliation is needed); this REPLACES
                  the exogenous PWMGR0 growth.
  China → world   China's net trade in the world market is the CASM regional
                  aggregate  Σ_c factor·(QE_c−QM_c)/100  (万t→Mt, rice paddy
                  ×0.70), OVERRIDING PEATSim's China proxy in world clearing.

The world model is first run uncoupled from its raw 2023 base through 2024 and
2025.  Each later year runs a damped Gauss–Seidel until both the fixed-point
price gap and the common-state world excess meet their tolerances.  Prices are
therefore fully endogenous:
world prices from global clearing, China's national price from CASM given the
world prices, province behaviour from the single national price.
"""

from __future__ import annotations

import numpy as np

from casm_prov.paths import BASE_PY, WORLD_PY, add_code_path

add_code_path(WORLD_PY)
add_code_path(BASE_PY)

from casm.calib import Calibration               # noqa: E402
from casm.model import Model, YearParams         # noqa: E402
from casm.simulate import Growth                 # noqa: E402
from casm.data import TBASE, TC                   # noqa: E402

from casm_prov.prov_data import (build_province_data, national_data,  # noqa: E402
                                 CASM_DIR)
from casm_prov.prov_reader import province_files                      # noqa: E402
from casm_prov.prov_model import RegionalModel                        # noqa: E402
from casm_prov.prov_simulate import (_advance_yp,                     # noqa: E402
                                     trade_allocation_weights)

from cw.data import Data as WorldData, CASM_MAP  # noqa: E402
from cw.calib import Calibration as WorldCalib   # noqa: E402
from cw.model import Model as WorldModel         # noqa: E402
from cw.simulate import _lag_from                # noqa: E402

class _WorldChina(WorldModel):
    """World model whose China net trade can be pinned exogenously (from CASM)
    for the linked commodities; all other regions/commodities stay behavioral.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.china_net = None  # {world_i: net_export_Mt} or None
        self.chn = None

    def forward(self, PRF, lag=None):
        if lag is None:
            lag = dict(AHV=self.AHVlag, YLD=self.YLDlag, PRD=self.PRDlag,
                       CRU=self.CRUlag, CON=self.CONlag)
        pr = self._prices(PRF)
        v = self._quantities(pr, lag, self.inter)
        v.update(pr)
        v["PRF"] = PRF
        v["NET_BEHAVIORAL"] = v["NET"].copy()
        pinned = np.zeros_like(v["NET"], dtype=bool)
        if self.china_net is not None and self.chn is not None:
            for i, net in self.china_net.items():
                v["NET"][i, self.chn] = net       # pin China's net export
                pinned[i, self.chn] = True
        v["NET_PINNED"] = pinned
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
        self.pmods, self.pdata, self.pnames = [], [], []
        files = province_files()
        available = {name for _, name, _ in files}
        unknown = set(only or ()) - available
        if unknown:
            raise ValueError(f"unknown province name(s): {sorted(unknown)}")
        for order, name, path in files:
            if only and name not in only:
                continue
            d = build_province_data(path, name)
            self.pmods.append(Model(d, Calibration(d)))
            self.pdata.append(d)
            self.pnames.append(name)
        self.rm = RegionalModel(self.nat_m, self.pmods)
        self.gr = Growth(str(CASM_DIR))
        self.qm_weights, self.qe_weights = trade_allocation_weights(self.pdata)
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
        self.PRF_WORLD_2023 = self.wc.PRF0.copy()
        self.PRF_LINK_BASE = None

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
        for ccode, (wcode, quantity_fac, _area_fac) in CASM_MAP.items():
            if ccode in self.EXCLUDE_LINK:
                continue
            if ccode not in self.idxC or wcode not in self.wd.ii:
                continue
            ci = self.idxC[ccode]
            wi = self.wd.ii[wcode]
            self.linked.setdefault(wi, []).append((ci, quantity_fac))
            self.c2world[ci] = (wi, quantity_fac)
        self.linked_world_i = sorted(self.linked)

    # ---- world prices -> CASM border prices (ratio around base) -----------
    def _apply_world_prices(self, nat_yp, PRF):
        if self.PRF_LINK_BASE is None:
            raise RuntimeError("world model must be warmed through 2025 before linking")
        for ci, (wi, fac) in self.c2world.items():
            base = self.PRF_LINK_BASE[wi]
            ratio = PRF[wi] / base if base > 0 else 1.0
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
        """Deviation linking around the aligned 2025 computational base.

        The world block is first advanced without CASM feedback from its raw
        2023 base through 2024 and 2025.  We then
        add the CASM regional net-trade *change* on top of the world model's
        own base China net.  At the base year the change is zero, so the world
        block still clears exactly."""
        now = self._reg_net(sol)
        return {wi: self.base_world_net[wi] + (now[wi] - self.base_reg_net[wi])
                for wi in self.linked}

    def _warm_world_to_2025(self):
        """Run the uncoupled world model through 2024-2025.

        Returns the solved 2025 state and the lag dictionary for 2026.  This
        aligns the world state with CASM's ``TBASE='2025'`` instead of treating
        the world's raw 2023 calibration as if it were a 2025 observation.
        """
        self.wm.china_net = None
        prf = self.PRF_WORLD_2023.copy()
        state = self.wm.forward(prf)
        lag = _lag_from(state, self.wm)
        for year in ("2024", "2025"):
            self.wm.set_year(year)
            state = self.wm.solve_world(PRF0=prf, lag=lag)
            self._log(
                f"世界预热 {year}: |excess|={state['resid']:.1e}"
            )
            prf = state["PRF"].copy()
            lag = _lag_from(state, self.wm)
        return state, lag

    # ---- run --------------------------------------------------------------
    def run(self, outer_iters=50, damp=0.4, tol=5e-4, world_tol=1e-4):
        # damp = weight on the freshly-cleared world price; the rest stays on
        # the previous outer value.  China is the dominant importer of the
        # thinnest world markets (esp. soybean), so heavy damping (<=0.4) is
        # needed to keep the province↔nation↔world Gauss–Seidel stable.
        if outer_iters < 1:
            raise ValueError("outer_iters must be positive")
        if not 0.0 < damp <= 1.0:
            raise ValueError("damp must lie in (0, 1]")
        if tol <= 0:
            raise ValueError("tol must be positive")
        if world_tol <= 0:
            raise ValueError("world_tol must be positive")

        C, H = self.C, self.H
        rm, nat_m = self.rm, self.nat_m

        res = {"world": {}, "nat": {}, "prov": {p: {} for p in self.pnames},
               "nrt": {p: {} for p in self.pnames}, "PRF": {}}

        # ---- align the world's raw 2023 base to CASM's 2025 base -----------
        wv_base, world_lag_2026 = self._warm_world_to_2025()
        self.PRF_LINK_BASE = wv_base["PRF"].copy()

        # ---- CASM computational base year (2025) ---------------------------
        tb = TBASE
        yps = [YearParams(m, tb) for m in self.pmods]
        nat_yp = YearParams(nat_m, tb)
        self._apply_world_prices(nat_yp, self.PRF_LINK_BASE)    # ratio = 1
        px0 = self.nat.PX0[tb].values.copy()
        px0[~nat_m.PXFREE] = 1.0
        sol = rm.solve_year(yps, nat_yp, px0, np.zeros(nat_m.n), np.zeros(nat_m.n))
        # 2025 references for deviation linking.
        self.base_world_net = {wi: wv_base["NET"][wi, self.wm.chn]
                               for wi in self.linked}
        self.base_reg_net = self._reg_net(sol)
        # The linked override equals the solved 2025 world net, so wv_base
        # remains a valid cleared state without recomputation.
        self.wm.china_net = self._china_net_to_world(sol)
        wv = wv_base
        self._log(f"{tb}(基年): CASM |F|={sol['resid']:.1e}  "
                  f"世界|excess|={np.max(np.abs(wv['excess'][self.wm.traded_i])):.1e}")
        self._store(res, tb, sol, wv, coupling_rel=0.0)
        prev = dict(yps=yps, nat_yp=nat_yp, sol=sol,
                    PRF=self.PRF_LINK_BASE.copy(), wlag=world_lag_2026)

        # ---- projection years --------------------------------------------
        for t in TC:
            yps = [_advance_yp(pv, m, self.gr, H, C, t)
                   for pv, m in zip(prev["yps"], self.pmods)]
            nat_yp = _advance_yp(prev["nat_yp"], nat_m, self.gr, H, C, t)
            self.wm.set_year(t)
            PRF = prev["PRF"].copy()
            px_start = prev["sol"]["px"].copy()
            px_start[~nat_m.PXFREE] = 1.0

            converged = False
            rel = np.inf
            world_resid = np.inf
            for k in range(outer_iters):
                # (a) world prices -> CASM; solve China+provinces
                self._apply_world_prices(nat_yp, PRF)
                sol = rm.solve_year(yps, nat_yp, px_start,
                                    prev["sol"]["QM"], prev["sol"]["QE"])
                # (b) China net trade -> world; clear world prices
                self.wm.china_net = self._china_net_to_world(sol)
                # Residual of the common state: both the regional and world
                # blocks are evaluated at this exact PRF.
                wv = self.wm.forward(PRF, lag=prev["wlag"])
                world_resid = float(
                    np.max(np.abs(wv["excess"][self.wm.traded_i]))
                )
                wv_clear = self.wm.solve_world(PRF0=PRF, lag=prev["wlag"])
                PRF_new = wv_clear["PRF"]
                if not np.isfinite(PRF_new).all() or (PRF_new[self.wm.traded_i] <= 0).any():
                    raise FloatingPointError(f"{t}: invalid world-price iterate")
                # Check all traded markets.  Unlinked prices also need to move
                # from the previous year's state to the current world solution.
                ti = self.wm.traded_i
                rel = float(np.max(np.abs((PRF_new[ti] - PRF[ti])
                                          / np.maximum(PRF[ti], 1e-9))))
                if rel < tol and world_resid < world_tol:
                    # wv and sol are evaluated at the same PRF.  Requiring the
                    # common-state excess prevents a small price gap from
                    # concealing an economically material world imbalance.
                    converged = True
                    break
                PRF = (1 - damp) * PRF + damp * PRF_new
                px_start = sol["px"].copy()
                px_start[~nat_m.PXFREE] = 1.0
            if not converged:
                raise RuntimeError(
                    f"{t}: province-world coupling failed after {outer_iters} "
                    f"iterations (relative price gap={rel:.2e}, tol={tol:.2e}; "
                    f"world excess={world_resid:.2e}, tol={world_tol:.2e})"
                )
            self._log(f"{t}: 外层{k+1}次  ΔP={rel:.1e}  CASM|F|={sol['resid']:.1e}  "
                      f"世界|excess|={world_resid:.1e}")
            self._store(res, t, sol, wv, coupling_rel=rel)
            prev = dict(yps=yps, nat_yp=nat_yp, sol=sol, PRF=PRF.copy(),
                        wlag=_lag_from(wv, self.wm))
        return res

    def _store(self, res, t, sol, wv, coupling_rel):
        # China PRD/CON in the world block remain PEATSim behavioral proxies
        # when China NET is pinned from CASM.  Mask those linked cells in the
        # reporting container so callers cannot accidentally combine the
        # proxy quantities with CASM-consistent trade.  Internal lagging still
        # uses the unmasked world state ``wv``.
        prd_report = wv["PRD"].copy()
        con_report = wv["CON"].copy()
        for wi in self.linked:
            prd_report[wi, self.wm.chn] = np.nan
            con_report[wi, self.wm.chn] = np.nan
        res["PRF"][t] = wv["PRF"].copy()
        res["world"][t] = {"PRF": wv["PRF"], "EXP": wv["EXP"], "IMP": wv["IMP"],
                           "PRD": prd_report, "CON": con_report,
                           "excess": wv["excess"], "coupling_rel": coupling_rel}
        res["nat"][t] = {k: sol[k] for k in ("QX", "QDT", "QM", "QE", "px", "PD")}
        nrt_total = np.zeros(len(self.C))
        for ip, (p, v) in enumerate(zip(self.pnames, sol["per"])):
            qm_p = self.qm_weights[ip] * sol["QM"]
            qe_p = self.qe_weights[ip] * sol["QE"]
            for k in ("QX", "AC", "YC", "QDF", "QDL", "QDP", "QDC", "QDO", "QDT"):
                res["prov"][p].setdefault(k, {})[t] = v[k]
            res["prov"][p].setdefault("QM", {})[t] = qm_p
            res["prov"][p].setdefault("QE", {})[t] = qe_p
            res["nrt"][p][t] = v["QDT"] + qe_p - v["QX"] - qm_p
            nrt_total += res["nrt"][p][t]
        res["nat"][t]["NRT_SUM"] = nrt_total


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
