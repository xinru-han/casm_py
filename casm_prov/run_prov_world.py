"""Driver for the three-level integrated model (省↔国↔世界, prices endogenous).

Outputs (under casm_prov/output_world/):
  世界价格.xlsx    endogenous world prices PRF for the linked commodities (年×品种)
  中国汇总.xlsx    China: 产量/国内需求/净进口/国内价格 (endogenous)
  净调运矩阵.xlsx  per-commodity province×year net interprovincial transfer
  各省结果/<序>-<名>.xlsx  per-province indicator tables

Usage:
  python3 -m casm_prov.run_prov_world
"""

from __future__ import annotations

import os
import sys
import time

import numpy as np
import pandas as pd

for p in ("/root/data/CASM", "/root/data/CASM/casm_python",
          "/root/data/CASM/casm_world"):
    if p not in sys.path:
        sys.path.insert(0, p)

from casm_prov.prov_world import Integrated
from casm_prov.prov_reader import province_files
from casm_prov import prov_output as po
from casm.data import TBASE, TC

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output_world")
PROV_OUT = os.path.join(OUT, "各省结果")
YEARS = [TBASE] + list(TC)

_BAD = ':\\/?*[]'


def _sn(name):
    for ch in _BAD:
        name = name.replace(ch, '每' if ch == '/' else '-')
    return name[:31]


def main(only=None):
    os.makedirs(PROV_OUT, exist_ok=True)
    t0 = time.time()
    integ = Integrated(only=only,
                       progress=lambda s: print("  ", s, " t=%.0fs" % (time.time() - t0)))
    res = integ.run()
    C, idx = integ.C, integ.idxC
    inv_w = {v: k for k, v in integ.wd.ii.items()}

    # ---- endogenous world prices for linked commodities ------------------
    codes = [c for c in po.COMMOD_CN if c in idx and idx[c] in integ.c2world]
    prf = {}
    for c in codes:
        wi, fac = integ.c2world[idx[c]]
        prf[f"{po.COMMOD_CN[c]}({inv_w[wi]})"] = [res["PRF"][t][wi] for t in YEARS]
    dfw = pd.DataFrame(prf, index=YEARS).T
    with pd.ExcelWriter(os.path.join(OUT, "世界价格.xlsx"), engine="openpyxl") as xw:
        dfw.to_excel(xw, sheet_name="世界价格(内生,千美元每吨)")

    # ---- China aggregates -------------------------------------------------
    disp = [c for c in po.COMMOD_CN if c in idx]
    prod, dom, netimp, price = {}, {}, {}, {}
    for c in disp:
        i = idx[c]
        prod[po.COMMOD_CN[c]] = [res["nat"][t]["QX"][i] for t in YEARS]
        dom[po.COMMOD_CN[c]] = [res["nat"][t]["QDT"][i] for t in YEARS]
        netimp[po.COMMOD_CN[c]] = [res["nat"][t]["QM"][i] - res["nat"][t]["QE"][i] for t in YEARS]
        price[po.COMMOD_CN[c]] = [res["nat"][t]["px"][i] for t in YEARS]
    with pd.ExcelWriter(os.path.join(OUT, "中国汇总.xlsx"), engine="openpyxl") as xw:
        pd.DataFrame(prod, index=YEARS).T.to_excel(xw, sheet_name="中国产量(万吨)")
        pd.DataFrame(dom, index=YEARS).T.to_excel(xw, sheet_name="中国国内需求(万吨)")
        pd.DataFrame(netimp, index=YEARS).T.to_excel(xw, sheet_name="中国净进口(万吨)")
        pd.DataFrame(price, index=YEARS).T.to_excel(xw, sheet_name="中国国内价格(元每吨)")

    # ---- net interprovincial transfer matrices ---------------------------
    def nrt_mat(code):
        i = idx[code]
        rows = {p: [res["nrt"][p][t][i] for t in YEARS] for p in integ.pnames}
        df = pd.DataFrame(rows, index=YEARS).T
        df.loc["全国合计"] = df.sum(axis=0)
        return df
    with pd.ExcelWriter(os.path.join(OUT, "净调运矩阵.xlsx"), engine="openpyxl") as xw:
        for code in ["RICE", "WHEA", "MAIZ", "SOYS", "PIGM", "CATM", "VEGT"]:
            if code in idx:
                nrt_mat(code).to_excel(xw, sheet_name=_sn(po.COMMOD_CN[code]))

    # ---- per-province workbooks ------------------------------------------
    order_of = {name: order for order, name, _ in province_files()}
    ind = [("产量(万吨)", "QX", 1.0), ("播种面积(万公顷)", "AC", 1.0),
           ("单产(公斤每公顷)", "YC", 1000.0), ("国内总需求(万吨)", "QDT", 1.0),
           ("食用消费(万吨)", "QDF", 1.0), ("饲用消费(万吨)", "QDL", 1.0),
           ("加工消费(万吨)", "QDP", 1.0), ("压榨消费(万吨)", "QDC", 1.0)]
    pcodes = [c for c in po.COMMOD_CN if c in idx]
    for pname in integ.pnames:
        rp = res["prov"][pname]
        p = os.path.join(PROV_OUT, f"{order_of.get(pname,0)}-{pname}.xlsx")
        with pd.ExcelWriter(p, engine="openpyxl") as xw:
            for sheet, key, scale in ind:
                rows = {po.COMMOD_CN[c]: [rp[key][t][idx[c]] * scale for t in YEARS]
                        for c in pcodes}
                pd.DataFrame(rows, index=YEARS).T.to_excel(xw, sheet_name=_sn(sheet))
            # net transfer
            rows = {po.COMMOD_CN[c]: [res["nrt"][pname][t][idx[c]] for t in YEARS]
                    for c in pcodes}
            pd.DataFrame(rows, index=YEARS).T.to_excel(xw, sheet_name="净调运(万吨,+调入)")
    print(f"wrote outputs to {OUT}  (total %.0fs)" % (time.time() - t0))
    return integ, res


if __name__ == "__main__":
    only = set(sys.argv[1:]) or None
    main(only)
