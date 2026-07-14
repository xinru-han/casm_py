"""Build a per-province CASM ``Data`` object (national control totals ×
provincial shares).

Correctness rule (the "中国净贸易口径必须正确" requirement): the **national
CASM computational base (2025) is authoritative**.  For every commodity and
every balance component we distribute that total across provinces using each
province's share observed in the balance workbooks, so

    Σ_p  (base component)_p  ==  national CASM component      (exactly)

which guarantees the province aggregate reproduces the national production,
demand and — therefore — net trade.  Provincial heterogeneity enters entirely
through the shares; the national totals never drift.

Share basis per component (from the provincial workbooks):
    QX0←产量  AC0←面积  QM0←进口  QE0←出口  QDF0←食用  QDL0←饲用
    QDP0/QDC0←加工(按品种是加工或压榨)  QDO0←其他
    QDW0/STV0←产量份额   QDS0←面积份额   (workbook lists none of these three)
Commodities the workbooks do not itemise (大麦/高粱/薯类/棉花/糖料作物/汇总口径)
use the province's normalised grain-production share.  Whenever a component has
no provincial values at all, the grain share is used — either way the shares
sum to 1, so national reproduction holds.

The provincial workbooks supply 2023 spatial shares, not a separate national
control total.  Those shares are applied to CASM's ``TBASE='2025'`` slot, with
the history slots held flat and national growth driving 2026-2035.
"""

from __future__ import annotations

import copy

import numpy as np

from casm_prov.paths import BASE_PY, CASM_DIR, PROV_DIR, add_code_path

add_code_path(BASE_PY)

from casm.data import Data, TAH, TBASE            # noqa: E402
from casm_prov.prov_reader import (read_province, province_files,  # noqa: E402
                                   SHEET_MAP)
from casm_prov import transport as _tr            # noqa: E402

_NAT = None
_SHARES = None

# CASM codes the provincial workbooks itemise
MAPPED = {code for code, _ in SHEET_MAP.values()}

# national symbol  ->  provincial share basis (a field name from the workbook)
_SYM_BASIS = {
    "QX0": "PRD", "AC0": "AREA", "QM0": "IMP", "QE0": "EXP",
    "QDF0": "FOOD", "QDL0": "FEED", "QDO0": "OTHER",
    "QDW0": "PRD", "STV0": "PRD", "QDS0": "AREA",
    # QDP0 / QDC0 both use the PROC basis, handled explicitly below
}
_QCOMPS = list(_SYM_BASIS) + ["QDP0", "QDC0"]


def national_data():
    global _NAT
    if _NAT is None:
        _NAT = Data(str(CASM_DIR))
    return _NAT


def _province_shares():
    """Cross-province shares: share[(name, c, basis)] with Σ_name = 1."""
    global _SHARES
    if _SHARES is not None:
        return _SHARES
    files = province_files()
    names = [name for _, name, _ in files]
    raw = {name: read_province(path) for _, name, path in files}

    bases = ["PRD", "AREA", "IMP", "EXP", "FOOD", "FEED", "PROC", "OTHER"]
    totals = {}                                   # (c, basis) -> Σ over provinces
    provval = {}                                  # (name, c, basis) -> value
    for name in names:
        for c, f in raw[name]["commodities"].items():
            for b in bases:
                v = float(f.get(b, 0.0) or 0.0)
                provval[(name, c, b)] = v
                totals[(c, b)] = totals.get((c, b), 0.0) + v

    if not names:
        raise FileNotFoundError(f"no provincial workbooks found under {PROV_DIR}")

    grain = np.array([raw[name]["grain_share"] or 0.0 for name in names], dtype=float)
    if not np.isfinite(grain).all() or (grain < 0).any():
        raise ValueError("provincial grain shares must be finite and non-negative")
    if grain.sum() > 0:
        grain /= grain.sum()
    else:
        grain[:] = 1.0 / len(names)
    gshare = dict(zip(names, grain))

    populations = np.array([raw[name]["pop"] or 0.0 for name in names], dtype=float)
    if not np.isfinite(populations).all() or (populations <= 0).any():
        bad = [name for name, pop in zip(names, populations) if not np.isfinite(pop) or pop <= 0]
        raise ValueError(f"missing or invalid provincial population: {bad}")
    populations /= populations.sum()
    pop_share = dict(zip(names, populations))

    def share(name, c, basis):
        tot = totals.get((c, basis), 0.0)
        if tot > 0:
            return provval.get((name, c, basis), 0.0) / tot
        return gshare[name]                       # no provincial signal -> grain share

    _SHARES = dict(names=names, raw=raw, share=share, gshare=gshare,
                   pop_share=pop_share)
    return _SHARES


def build_province_data(path, prov_name=""):
    nat = national_data()
    d = copy.deepcopy(nat)
    C = d.C
    tb = TBASE
    ps = _province_shares()
    share, gshare = ps["share"], ps["gshare"]
    name = prov_name
    if name not in ps["raw"]:
        raise KeyError(f"unknown province {name!r}")
    theta_pop = ps["pop_share"][name]

    # national household split of each commodity's food demand
    hh_share = {}
    for c in C:
        tot = sum(nat.QDFH0[h].loc[c, tb] for h in d.H)
        hh_share[c] = ({h: nat.QDFH0[h].loc[c, tb] / tot for h in d.H}
                       if tot > 0 else {h: 0.0 for h in d.H})

    # ---- distribute national totals by provincial share -------------------
    for c in C:
        if c in MAPPED:
            proc_sh = share(name, c, "PROC")
            for sym in _QCOMPS:
                if sym == "QDP0":
                    sh = proc_sh
                elif sym == "QDC0":
                    sh = proc_sh
                else:
                    sh = share(name, c, _SYM_BASIS[sym])
                getattr(d, sym).loc[c, tb] = getattr(nat, sym).loc[c, tb] * sh
        else:
            sh = gshare[name]
            for sym in _QCOMPS:
                getattr(d, sym).loc[c, tb] = getattr(nat, sym).loc[c, tb] * sh
        # household food split from national shares
        for h in d.H:
            d.QDFH0[h].loc[c, tb] = d.QDF0.loc[c, tb] * hh_share[c][h]

    # ---- interprovincial net-transfer audit reference ---------------------
    com = ps["raw"][name]["commodities"]
    d.NRT0 = {c: (com[c].get("NETIN", 0.0) - com[c].get("NETOUT", 0.0))
              if c in com else 0.0 for c in C}

    # ---- province macro: population at province scale, income national ----
    for h in d.H:
        d.POPH0.loc[h, :] = nat.POPH0.loc[h, :] * theta_pop
    d.GDPT0 = nat.GDPT0 * theta_pop

    # Rebuild the provincial accounting totals before using them below.
    _recompute_base(d, tb)

    # ---- transport wedge: local price = national hub price ± freight -------
    # Prefer the workbook's observed domestic net-flow direction.  If it is
    # absent/zero, use the calibrated accounting residual that removes the
    # province's allocated international imports and exports.
    # calibrating at the local price keeps base reproduction while giving each
    # province a differentiated price response.  Stored on d.price_wedge (元/吨,
    # aligned to C) so the regional solver perturbs the hub price per province.
    wedge = np.zeros(len(C))
    for i, c in enumerate(C):
        p_hub = nat.PX0.loc[c, tb]
        if p_hub <= 0:
            continue
        reported_nrt = float(d.NRT0.get(c, 0.0))
        accounting_nrt = (d.QDT0.loc[c, tb] + d.QE0.loc[c, tb]
                          - d.QX0.loc[c, tb] - d.QM0.loc[c, tb])
        signal = reported_nrt if abs(reported_nrt) > 1e-12 else accounting_nrt
        sign = float(np.sign(signal))
        if sign == 0.0:
            continue
        w = sign * _tr.freight(c, name)
        cap = _tr.WEDGE_CAP * p_hub
        wedge[i] = float(np.clip(w, -cap, cap))
    d.price_wedge = wedge
    # bake the wedge into the province's own base prices so Calibration derives
    # intercepts consistent with the local price (base quantities unchanged)
    d.PX0.loc[:, tb] = nat.PX0[tb].values + wedge
    d.PD0.loc[:, tb] = d.PX0[tb].values
    for t in TAH:
        if t != tb:
            d.PX0[t] = d.PX0[tb]
            d.PD0[t] = d.PD0[tb]

    # hold the base flat across the history slots 2023/2024
    for sym in _QCOMPS + ["YC0"]:
        df = getattr(d, sym)
        for t in TAH:
            if t != tb:
                df[t] = df[tb]
    for h in d.H:
        for t in TAH:
            if t != tb:
                d.QDFH0[h][t] = d.QDFH0[h][tb]
                d.QDFHPC0[h][t] = d.QDFHPC0[h][tb]
    for sym in ("QDFPC0", "QDT0", "QDTB0", "QBA10"):
        df = getattr(d, sym)
        for t in TAH:
            if t != tb:
                df[t] = df[tb]
    for t in TAH:
        d.POPH0[t] = d.POPH0[tb]

    d.prov_name = name
    d.theta = gshare[name]
    return d


def _recompute_base(d, tb):
    C = d.C
    ac = d.AC0[tb].values
    with np.errstate(divide="ignore", invalid="ignore"):
        yc = np.where(ac != 0, d.QX0[tb].values / np.where(ac != 0, ac, 1.0), 0.0)
    d.YC0.loc[:, tb] = yc

    for h in d.H:
        pop = d.POPH0.loc[h, tb]
        v = (d.QDFH0[h][tb].values / pop * 1000) if pop else np.zeros(len(C))
        d.QDFHPC0[h].loc[:, tb] = v
    popall = sum(d.POPH0.loc[h, tb] for h in d.H)
    d.QDFPC0.loc[:, tb] = (d.QDF0[tb].values / popall * 1000 * 2) if popall else 0.0

    qdfh_sum = sum(d.QDFHPC0[h][tb].values * d.POPH0.loc[h, tb] / 1000 for h in d.H)
    d.QDT0.loc[:, tb] = (qdfh_sum + d.QDL0[tb].values + d.QDS0[tb].values
                         + d.QDP0[tb].values + d.QDC0[tb].values
                         + d.QDW0[tb].values + d.QDO0[tb].values
                         + d.STV0[tb].values)
    d.QDTB0.loc[:, tb] = d.QX0[tb].values + d.QM0[tb].values - d.QE0[tb].values
    d.QBA10.loc[:, tb] = d.QDTB0[tb].values - d.QDT0[tb].values


if __name__ == "__main__":
    # verify national reproduction: Σ_provinces == national CASM
    nat = national_data()
    tb = TBASE
    C = nat.C
    agg = {s: np.zeros(len(C)) for s in ("QX0", "QDT0", "QM0", "QE0")}
    for order, name, path in province_files():
        d = build_province_data(path, name)
        for s in agg:
            agg[s] += getattr(d, s)[tb].values
    idx = {c: i for i, c in enumerate(C)}
    print("Σ_provinces vs national CASM (base year), key commodities:")
    for c in ["RICE", "WHEA", "MAIZ", "SOYS", "PIGM"]:
        i = idx[c]
        nnet = nat.QM0[tb].values[i] - nat.QE0[tb].values[i]
        anet = agg["QM0"][i] - agg["QE0"][i]
        print(f"  {c}: QXΣ={agg['QX0'][i]:8.1f}(nat {nat.QX0[tb].values[i]:8.1f}) "
              f"QDTΣ={agg['QDT0'][i]:8.1f}(nat {nat.QDT0[tb].values[i]:8.1f}) "
              f"netΣ={anet:+8.1f}(nat {nnet:+8.1f})")
