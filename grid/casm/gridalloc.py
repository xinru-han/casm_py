"""Gridded crop-land competition for the four GAEZ-covered crops.

The national area-supply of rice, wheat, maize and soybean is replaced by
a 5-arcmin allocation over China's cropland (SPAM2010 base + GAEZ v4
suitability, built by build_grid.py).  Each cell k holds a fixed amount
of land L_k already in these four crops; that land is split between them
by a logit whose deterministic term is per-hectare expected revenue:

    u(k,c)   = (yx(k,c)/ȳx_c) * (PX_c/PX0_c)          relative revenue
    s(k,c)   = b(k,c) * exp(θ_c * u(k,c)) / Σ_c' ...  land share, Σ_c=1
    P_c(PX)  = Σ_k L_k * s(k,c)                       national physical land
    AC_c(PX) = κ_c * P_c(PX)                          national sown area (CASM)

`b(k,c)` is calibrated so that at base prices the shares reproduce SPAM's
observed cell pattern exactly, hence P_c = SPAM area and AC_c = CASM AC0.
`θ_c` is calibrated so the national own-price area elasticity equals the
CASM value EAP(c,c); cross-price and the geographic ceiling then emerge
endogenously -- raising one crop's price bids land away from its
neighbours cell by cell, and it gains most where its GAEZ yield (yx) is
high, i.e. in its comparative-advantage zones.  `κ_c = AC0_c / P0_c` is
the harvested-to-physical (cropping-intensity) ratio.

The map PX -> AC is closed form and differentiable, so plugging it into
Model.forward keeps the MCP unknowns unchanged (PX only): the grid is a
big spatial area-supply function, and equilibrium prices make national
demand meet this geographically bounded supply.
"""

from __future__ import annotations

import os

import numpy as np

from .data import TBASE

GRIDDED = ("RICE", "WHEA", "MAIZ", "SOYS")
_DEFAULT_NPZ = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "griddata", "china_grid.npz")


class GridAllocator:
    """Calibrated spatial land-competition block for the four crops."""

    def __init__(self, d, cal, npz_path=None, entry=0.0, premium=None):
        """`entry` (>=0) seeds a tiny latent share, proportional to GAEZ
        suitability, for crops absent from a cell so a large price rise can
        pull land into empty but suitable cells.  entry=0 (default) means
        land only reallocates among crops already present -> base is
        reproduced to machine precision."""
        z = np.load(npz_path or _DEFAULT_NPZ, allow_pickle=True)
        self.crops = list(GRIDDED)
        self.row, self.col = z["row"], z["col"]
        self.lat, self.lon = z["lat"], z["lon"]
        self.prov_id = z["prov_id"] if "prov_id" in z.files else None
        self.prov_names = list(z["prov_names"]) if "prov_names" in z.files \
            else None
        # per-crop producer support premium (e.g. target-price subsidy);
        # farmers allocate land as if the price were PX*(1+premium)
        self.premium = np.zeros(len(GRIDDED))
        for c, val in (premium or {}).items():
            self.premium[self.crops.index(c)] = float(val)
        self.L = z["L_grid"].astype(np.float64)          # ha in the 4 crops
        nK = self.L.size
        nC = len(self.crops)

        A0 = np.column_stack([z[f"A0_{c}"] for c in self.crops])   # ha
        yx = np.column_stack([z[f"yx_{c}"] for c in self.crops]).astype(float)
        self.yx = yx
        Lsafe = np.where(self.L > 0, self.L, 1.0)
        s0 = A0 / Lsafe[:, None]                          # base cell shares
        s0 = np.clip(s0, 0.0, 1.0)
        self.s0 = s0

        # relative suitability r(k,c) = yx / area-weighted-mean yx_c
        ybar = (A0 * yx).sum(0) / np.maximum(A0.sum(0), 1.0)
        self.ybar = ybar
        r = yx / np.where(ybar > 0, ybar, 1.0)[None, :]
        self.r = r

        # base prices / national areas / target own elasticities from CASM
        self.PX0 = np.array([d.PX0.loc[c, TBASE] for c in self.crops])
        self.AC0 = np.array([d.AC0.loc[c, TBASE] for c in self.crops])
        eap_own = np.array([d.EAP.loc[c, c] for c in self.crops])

        # theta_c to match national own-price area elasticity to EAP(c,c)
        w = self.L[:, None] * s0
        num = eap_own * w.sum(0)
        den = (self.L[:, None] * r * s0 * (1.0 - s0)).sum(0)
        self.theta = np.where(den > 0, num / np.maximum(den, 1e-12), 0.0)

        # base multiplier b so shares reproduce s0 at base prices
        u0 = r * 1.0                          # PX/PX0 = 1 at base
        self.b = s0 * np.exp(-self.theta[None, :] * u0)
        if entry > 0:
            seed = entry * (yx / np.maximum(yx.max(0), 1.0))
            self.b = np.where(s0 > 0, self.b, seed * self.b[s0 > 0].mean()
                              if (s0 > 0).any() else seed)
        self.entry = entry

        # physical base land and harvested/physical ratio
        self.P0 = (self.L[:, None] * s0).sum(0)           # ha
        self.kappa = self.AC0 / np.maximum(self.P0 / 1e4, 1e-9)  # AC0 in 10k ha
        self._last_s = s0

    # ------------------------------------------------------------------
    def shares(self, px):
        """cell shares s(k,c) at national prices px (len-4, same order)."""
        ratio = np.asarray(px, float) * (1.0 + self.premium) / self.PX0
        u = self.r * ratio[None, :]
        e = self.b * np.exp(self.theta[None, :] * u)
        s = e / np.maximum(e.sum(1, keepdims=True), 1e-300)
        self._last_s = s
        return s

    def national_area(self, px):
        """CASM national sown area (10k ha) of the four crops at prices px."""
        s = self.shares(px)
        P = (self.L[:, None] * s).sum(0) / 1e4            # 10k ha physical
        return self.kappa * P                             # 10k ha sown

    # ------------------------------------------------------------------
    def cell_area(self, px):
        """per-cell sown area (10k ha) of each crop, shape (nK, 4)."""
        s = self.shares(px)
        return self.kappa[None, :] * self.L[:, None] * s / 1e4
