"""Gridded crop-land competition for the four GAEZ-covered crops.

The national area-supply of rice, wheat, maize and soybean is replaced by
a 5-arcmin allocation over China's four-crop footprint (SPAM2020 by
default, with a SPAM2010 fallback, plus GAEZ v4
suitability, built by build_grid.py).  Each cell k holds a fixed amount
of land L_k already in these four crops; that land is split between them
by a logit whose deterministic term is a relative gross-revenue signal:

    q_c      = (PX_c/PX0_c) / GEOMEAN_c(PX_c/PX0_c)   relative price
    u(k,c)   = (yx(k,c)/ȳx_c) * q_c                    revenue signal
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
Model.forward keeps the core MCP unknown groups unchanged (PX, QM and QE):
the grid is a spatial area-supply function, and equilibrium prices make national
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
        entry = float(entry)
        if not np.isfinite(entry) or entry < 0:
            raise ValueError(f"entry must be finite and non-negative, got {entry!r}")

        path = npz_path or _DEFAULT_NPZ
        self.crops = list(GRIDDED)
        required = {"row", "col", "lat", "lon", "L_grid", "crops"}
        required.update(f"A0_{c}" for c in self.crops)
        required.update(f"yx_{c}" for c in self.crops)
        with np.load(path, allow_pickle=False) as z:
            missing = required - set(z.files)
            if missing:
                raise ValueError(f"grid file {path} is missing arrays: {sorted(missing)}")
            stored_crops = tuple(str(c) for c in z["crops"])
            if stored_crops != GRIDDED:
                raise ValueError(
                    f"grid crop order {stored_crops!r} does not match {GRIDDED!r}"
                )
            self.row = z["row"].copy()
            self.col = z["col"].copy()
            self.lat = z["lat"].copy()
            self.lon = z["lon"].copy()
            self.prov_id = z["prov_id"].copy() if "prov_id" in z.files else None
            self.prov_names = list(z["prov_names"]) if "prov_names" in z.files \
                else None
            self.L = z["L_grid"].astype(np.float64, copy=True)
            A0 = np.column_stack([z[f"A0_{c}"] for c in self.crops]).astype(
                np.float64, copy=True
            )
            yx = np.column_stack([z[f"yx_{c}"] for c in self.crops]).astype(
                np.float64, copy=True
            )

        nK = self.L.size
        arrays = (self.row, self.col, self.lat, self.lon)
        if nK == 0 or any(a.shape != (nK,) for a in arrays):
            raise ValueError(f"grid file {path} has inconsistent cell dimensions")
        if A0.shape != (nK, len(self.crops)) or yx.shape != A0.shape:
            raise ValueError(f"grid file {path} has inconsistent crop-array dimensions")
        if (self.prov_id is None) != (self.prov_names is None):
            raise ValueError("grid file must contain both prov_id and prov_names, or neither")
        if self.prov_id is not None and self.prov_id.shape != (nK,):
            raise ValueError(f"grid file {path} has inconsistent province dimensions")
        if (not np.isfinite(self.L).all() or (self.L <= 0).any()
                or not np.isfinite(A0).all() or (A0 < 0).any()
                or not np.isfinite(yx).all() or (yx < 0).any()):
            raise ValueError(f"grid file {path} contains invalid land/area/yield values")
        if not np.allclose(A0.sum(axis=1), self.L, rtol=1e-10, atol=1e-6):
            raise ValueError("L_grid must equal the sum of the four A0 crop areas")

        # per-crop producer support premium (e.g. target-price subsidy);
        # farmers allocate land as if the price were PX*(1+premium)
        self.premium = np.zeros(len(GRIDDED))
        for c, val in (premium or {}).items():
            c = str(c).strip().upper()
            if c not in self.crops:
                raise ValueError(f"premium specified for non-gridded crop: {c}")
            val = float(val)
            if not np.isfinite(val) or val <= -1.0:
                raise ValueError(
                    f"premium for {c} must be finite and greater than -1, got {val!r}"
                )
            self.premium[self.crops.index(c)] = val
        nC = len(self.crops)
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
        if (not np.isfinite(self.PX0).all() or (self.PX0 <= 0).any()
                or not np.isfinite(self.AC0).all() or (self.AC0 <= 0).any()
                or not np.isfinite(eap_own).all() or (eap_own < 0).any()):
            raise ValueError("CASM grid calibration requires positive prices/areas "
                             "and non-negative own-area elasticities")

        # Normalising by the geometric mean of the four price ratios makes
        # allocation homogeneous of degree zero in prices, matching the
        # zero row sums of CASM's EAP matrix.  Under this normalisation each
        # own elasticity depends linearly on all theta values at the base, so
        # calibrate the four theta values jointly rather than crop by crop.
        w = self.L[:, None] * s0
        physical0 = w.sum(0)
        elasticity_map = np.empty((nC, nC))
        for j in range(nC):
            for c in range(nC):
                dlog_q = float(c == j) - 1.0 / nC
                dscore = r[:, c] * dlog_q  # coefficient on theta[c]
                ds = s0[:, j] * (float(j == c) - s0[:, c]) * dscore
                elasticity_map[j, c] = (self.L * ds).sum() / physical0[j]
        if np.linalg.cond(elasticity_map) > 1e10:
            raise ValueError("grid own-elasticity calibration is ill-conditioned")
        self.theta = np.linalg.solve(elasticity_map, eap_own)
        if (self.theta < -1e-10).any() or not np.isfinite(self.theta).all():
            raise ValueError("grid calibration produced invalid revenue sensitivities")
        self.theta = np.maximum(self.theta, 0.0)
        self.elasticity_map = elasticity_map

        # Base log-multiplier so shares reproduce s0 at base prices.  Keeping
        # this in log space avoids exp overflow for large price scenarios.
        u0 = r * 1.0                          # PX/PX0 = 1 at base
        positive = s0 > 0
        self.log_b = np.full_like(s0, -np.inf)
        self.log_b[positive] = (np.log(s0[positive])
                                - np.broadcast_to(self.theta, s0.shape)[positive]
                                * u0[positive])
        if entry > 0:
            seed = entry * (yx / np.maximum(yx.max(0), 1.0))
            base_b = np.exp(self.log_b[positive]).mean()
            latent = seed * base_b
            seeded = (~positive) & (latent > 0)
            self.log_b[seeded] = np.log(latent[seeded])
        self.b = np.exp(self.log_b)  # retained for diagnostics/backward use
        self.entry = entry

        # physical base land and harvested/physical ratio
        self.P0 = (self.L[:, None] * s0).sum(0)           # ha
        self.kappa = self.AC0 / np.maximum(self.P0 / 1e4, 1e-9)  # AC0 in 10k ha
        self._last_s = s0

    # ------------------------------------------------------------------
    def shares(self, px):
        """cell shares s(k,c) at national prices px (len-4, same order)."""
        px = np.asarray(px, dtype=float)
        if px.shape != (len(self.crops),):
            raise ValueError(f"px must have shape ({len(self.crops)},), got {px.shape}")
        if not np.isfinite(px).all() or (px <= 0).any():
            raise ValueError("all gridded-crop prices must be finite and positive")
        log_ratio = np.log(px) + np.log1p(self.premium) - np.log(self.PX0)
        log_ratio -= log_ratio.mean()
        if np.max(log_ratio) > 700:
            raise ValueError("relative gridded-crop prices are too large to evaluate")
        ratio = np.exp(log_ratio)
        u = self.r * ratio[None, :]
        score = self.log_b + self.theta[None, :] * u
        row_max = np.max(score, axis=1, keepdims=True)
        if not np.isfinite(row_max).all():
            raise ValueError("effective gridded-crop prices are too large to evaluate")
        e = np.exp(score - row_max)
        s = e / e.sum(axis=1, keepdims=True)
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
