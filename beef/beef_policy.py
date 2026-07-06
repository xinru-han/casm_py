"""Beef (CATM) trade-policy simulation on the CASM Python model.

Reproduces the mechanism documented in
`牛肉政策模拟_精细方案说明.md` (run 2026-06-23):

* Beef baseline path: every beef production/consumption exogenous growth
  rate is set to 0; only the international price growth (PWMGR/PWEGR) is
  kept, per the user's instruction.
* Quota policy (quantity-driven): net import is fixed to
  M*(alpha)=Q+alpha*(M0-Q); the beef producer price adjusts so the market
  clears; the over-quota tariff enters only the consumer price through the
  weighted tariff index omega:  PD = PX * omega * mu.
* Tariff policy (price-driven): the beef producer price is fixed
  exogenously to base_PX * import_price_index; production, demand and net
  trade adjust; consumer price PD = PX * mu.

The full general-equilibrium system is re-solved for every scenario
(other markets adjust through cross-price and feed linkages).
"""

from __future__ import annotations

import numpy as np

from casm.simulate import run_base

CASM_DIR = "/root/data/CASM/CASM20260514"

# --- reference constants from the June run (method-notes csv) -----------
MU = 2.495355662461044          # retail margin PCS/PRCMT(2025)
TAU_INDEX = 1.491071429         # over-quota price index (67% vs 12% tariff)
BASE_PP_JUN = 27542.5           # their beef base producer price (2025)

# beef growth rates zeroed except international price (PWMGR/PWEGR kept)
def beef_zero_overrides(years=range(2026, 2036), households=("HHDHR", "HHDHU",
                                                             "HHDOR", "HHDOU")):
    ov = {"ASMGR0": {}, "AFHGR0": {}, "APGR0": {}, "AAGR0": {}, "AYGR0": {}}
    for y in years:
        y = str(y)
        for sym in ("ASMGR0", "APGR0", "AAGR0", "AYGR0"):
            ov[sym][("CATM", y)] = 0.0
        for h in households:
            ov["AFHGR0"][("CATM", h, y)] = 0.0
    return ov


def omega(Mstar, Q, tau_index=TAU_INDEX):
    """Weighted tariff index: within-quota at 1, over-quota at tau_index."""
    within = min(Mstar, Q)
    over = max(Mstar - Q, 0.0)
    return (within * 1.0 + over * tau_index) / Mstar


class BeefPolicy:
    def __init__(self, price_scale=1.0):
        """price_scale rescales the beef base producer price so the model's
        reported beef prices align with a chosen data vintage
        (1.0 = current 0DATA; BASE_PP_JUN/24870 reproduces the June run)."""
        self.scale = price_scale
        ov = beef_zero_overrides()
        d, cal, m, res = run_base(CASM_DIR, growth_overrides=ov)
        self.d, self.cal, self.m, self.res = d, cal, m, res
        self.state = res["_state"]           # year -> (YearParams, solution)
        self.ci = m.cidx["CATM"]
        self.base_pp = d.PX0.loc["CATM", "2025"]   # native base price

    # -- helpers -------------------------------------------------------
    def _clone_yp(self, yp):
        import copy
        return copy.copy(yp)

    def baseline(self, year):
        yp, v = self.state[year]
        net = v["QM"][self.ci] - v["QE"][self.ci]
        return dict(production=v["QX"][self.ci], net_import=net,
                    producer_price=v["PX"][self.ci],
                    total_demand=v["QDT"][self.ci], food=v["QDF"][self.ci])

    def solve_quota(self, year, Q, alpha, M0):
        """Fixed net import M*=Q+alpha*(M0-Q); price clears; PD=PX*omega*mu."""
        yp0, v0 = self.state[year]
        yp = self._clone_yp(yp0)
        Mstar = Q + alpha * (M0 - Q)
        w = omega(Mstar, Q)
        ci = self.ci
        yp.qm_fix = {ci: Mstar}
        yp.no_trade = {ci}
        # producer price is solved purely from the net-import balance
        # (demand & production both respond to the producer price); the
        # over-quota tariff index omega enters ONLY the reported consumer
        # price, not the demand function -> PD stays PX (default).
        px0 = v0["PX"].copy()
        px0[~self.m.PXFREE] = 1.0
        v = self.m.solve_year(yp, px0, v0["QM"], v0["QE"])
        return self._report(v, weighted_tariff_index=w, target=Mstar)

    def solve_tariff(self, year, import_price_index):
        """Beef producer price fixed to base*index; PD=PX*mu; trade endogenous."""
        yp0, v0 = self.state[year]
        yp = self._clone_yp(yp0)
        ci = self.ci
        # index applies to that year's baseline producer price (which grows
        # along the path with the international price), not the 2025 base
        px_beef = v0["PX"][ci] * import_price_index
        yp.px_fix = {ci: px_beef}
        yp.no_trade = {ci}
        # demand responds to the producer price (PD=PX at base by
        # calibration); mu enters only the reported consumer price.
        px0 = v0["PX"].copy()
        px0[~self.m.PXFREE] = 1.0
        v = self.m.solve_year(yp, px0, v0["QM"], v0["QE"])
        return self._report(v, weighted_tariff_index=1.0)

    def _report(self, v, weighted_tariff_index=1.0, target=None):
        ci = self.ci
        net = v["QM"][ci] - v["QE"][ci]
        pp = v["PX"][ci] * self.scale
        return dict(production=v["QX"][ci], net_import=net,
                    producer_price=pp,
                    consumer_price=pp * weighted_tariff_index * MU,
                    total_demand=v["QDT"][ci], food=v["QDF"][ci],
                    weighted_tariff_index=weighted_tariff_index,
                    target_net_import=target, resid=v["resid"])
