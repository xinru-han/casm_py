"""Regional-equilibrium solver linking the provincial CASM models.

Economics (v1, "law of one price" spatial equilibrium):

* one national producer price per commodity per year;
* each province supplies / demands at that price through the national
  behavioural equations calibrated to its 2025 control levels, allocated
  using provincial structure observed in 2023 (province Model);
* a national trade *pool* aggregates every province and clears international
  imports/exports against world-price parity — this is exactly the national
  CASM's TRADEEQ + export/import complementarity, but with

      QX_pool(px) = Σ_p QX_p(px)      QDT_pool(px) = Σ_p QDT_p(px)

International trade is solved at the national pool level.  The reporting layer
then locates gross imports and exports using fixed provincial base shares and
defines genuine interprovincial net inflow by the material balance

    NRT_p(c) = QDT_p(c) + QE_p(c) - QX_p(c) - QM_p(c),

so ``sum_p NRT_p(c) = 0``.  This allocation does not identify bilateral flows.

The single-year problem therefore has the *same* unknowns and equations as the
national model (national Model supplies the layout, masks and world-price
block); only ``forward`` is replaced by the province sum.  We reuse the
Fischer–Burmeister semismooth-Newton machinery unchanged in spirit.
"""

from __future__ import annotations

import numpy as np

from casm_prov.paths import BASE_PY, add_code_path

add_code_path(BASE_PY)

from casm.model import Model, YearParams   # noqa: E402
from casm.data import TBASE                # noqa: E402


class RegionalModel:
    def __init__(self, nat_model: Model, prov_models):
        self.nat = nat_model            # national layout / world-price block
        self.provs = list(prov_models)  # per-province Model objects
        if not self.provs:
            raise ValueError("RegionalModel requires at least one provincial model")
        self.n = nat_model.n

    # ---- aggregate forward: sum the provincial forwards at price px --------
    # Each province sees its LOCAL price = national hub price px + its transport
    # wedge (元/吨, from prov_data / transport.py); the national trade block
    # still uses the hub price px.
    def forward_agg(self, px, yps):
        n = self.n
        if len(yps) != len(self.provs):
            raise ValueError(
                f"YearParams/model mismatch: {len(yps)} != {len(self.provs)}"
            )
        QX = np.zeros(n)
        QDT = np.zeros(n)
        per = []
        for pm, yp in zip(self.provs, yps):
            wedge = getattr(pm.d, "price_wedge", None)
            if wedge is None:
                px_loc = px
            else:
                floor = np.maximum(1e-6 * pm.d.PX0[TBASE].to_numpy(), 1e-9)
                px_loc = np.where(px > 0, np.maximum(px + wedge, floor), px)
            if not np.isfinite(px_loc).all() or (px_loc[pm.PXFREE] <= 0).any():
                raise FloatingPointError("non-finite or non-positive provincial price")
            v = pm.forward(px_loc, yp)
            if not np.isfinite(v["QX"]).all() or not np.isfinite(v["QDT"]).all():
                raise FloatingPointError("non-finite provincial supply or demand")
            QX += v["QX"]
            QDT += v["QDT"]
            per.append(v)
        PD = np.where(self.nat.IPD, px * (1.0 + self.nat.MARGD), 0.0)
        return QX, QDT, PD, per

    # ---- residual over the national unknown layout ------------------------
    def residual(self, z, yps, nat_yp, qm_fix_vals=None):
        m = self.nat
        iP, iM, iE = m._unknown_layout(nat_yp)
        nP, nM = len(iP), len(iM)
        n = self.n
        px = np.zeros(n)
        px[iP] = np.exp(z[:nP])
        if not np.isfinite(px[iP]).all():
            return np.full_like(z, 1e100)
        QM = np.zeros(n)
        if qm_fix_vals is not None:
            QM += qm_fix_vals
        QM[iM] = z[nP:nP + nM]
        QE = np.zeros(n)
        QE[iE] = z[nP + nM:]

        QX, QDT, PD, _ = self.forward_agg(px, yps)
        F = np.empty_like(z)
        F[:nP] = (QX[iP] + QM[iP] - QE[iP] - QDT[iP]) / m.scale_q[iP]

        gapE = (px[iE] - nat_yp.PWE[iE] * nat_yp.EXCH * (1.0 - m.MARGWE[iE])) / m.scale_p[iE]
        gapM = (nat_yp.PWM[iM] * nat_yp.EXCH * (1.0 + m.MARGWM[iM]) - PD[iM]) / m.scale_p[iM]
        qe = QE[iE] / m.scale_q[iE]
        qm = QM[iM] / m.scale_q[iM]

        def fb(a, b):
            return np.sqrt(a * a + b * b + 1e-24) - a - b

        F[nP:nP + nM] = fb(qm, gapM)
        F[nP + nM:] = fb(qe, gapE)
        if not np.isfinite(F).all():
            return np.full_like(z, 1e100)
        return F

    def _jacobian(self, z, F, yps, nat_yp, qm_fix_vals):
        m = len(z)
        J = np.empty((m, m))
        for j in range(m):
            h = 1e-7 * max(1.0, abs(z[j]))
            zj = z.copy()
            zj[j] += h
            J[:, j] = (self.residual(zj, yps, nat_yp, qm_fix_vals) - F) / h
        return J

    # ---- one-year regional solve ------------------------------------------
    def solve_year(self, yps, nat_yp, px0, qm0, qe0, qm_fix_vals=None,
                   tol=1e-9, maxit=100):
        m = self.nat
        iP, iM, iE = m._unknown_layout(nat_yp)
        nP, nM, nE = len(iP), len(iM), len(iE)
        z = np.concatenate([np.log(np.where(px0[iP] > 0, px0[iP], 1.0)),
                            np.maximum(qm0[iM], 0.0),
                            np.maximum(qe0[iE], 0.0)])
        F = self.residual(z, yps, nat_yp, qm_fix_vals)
        for _ in range(maxit):
            nrm = np.linalg.norm(F, np.inf)
            if nrm < tol:
                break
            J = self._jacobian(z, F, yps, nat_yp, qm_fix_vals)
            try:
                dz = np.linalg.solve(J, -F)
            except np.linalg.LinAlgError:
                dz = np.linalg.lstsq(J, -F, rcond=None)[0]
            step = np.max(np.abs(dz[:nP])) if nP else 0.0
            if step > 2.0:
                dz *= 2.0 / step
            lam, ok = 1.0, False
            f0 = 0.5 * float(F @ F)
            for _ls in range(40):
                z_try = z + lam * dz
                F_try = self.residual(z_try, yps, nat_yp, qm_fix_vals)
                if 0.5 * float(F_try @ F_try) < f0 * (1 - 1e-4 * lam) or \
                   np.linalg.norm(F_try, np.inf) < nrm * 0.999:
                    ok = True
                    break
                lam *= 0.5
            if not ok:
                break
            z, F = z_try, F_try
        nrm = float(np.linalg.norm(F, np.inf))
        if not np.isfinite(nrm) or nrm > tol:
            raise RuntimeError(
                f"regional MCP solve failed: |F|={nrm:.2e}, tolerance={tol:.2e}"
            )

        n = self.n
        px = np.zeros(n)
        px[iP] = np.exp(z[:nP])
        QM = np.zeros(n)
        if qm_fix_vals is not None:
            QM += qm_fix_vals
        QM[iM] = np.maximum(z[nP:nP + nM], 0.0)
        QE = np.zeros(n)
        QE[iE] = np.maximum(z[nP + nM:], 0.0)
        QX, QDT, PD, per = self.forward_agg(px, yps)
        return {"px": px, "QM": QM, "QE": QE, "PD": PD,
                "QX": QX, "QDT": QDT, "per": per, "resid": nrm}
