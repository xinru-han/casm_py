"""Driver: solve the regional (provincial) CASM baseline and write results.

Outputs (under casm_prov/output/):
  全国汇总.xlsx              national pool aggregates + prices
  净调运矩阵.xlsx            per-commodity province x year net-transfer matrices
  各省结果/<order>-<名>.xlsx per-province indicator tables

Usage:
  python3 -m casm_prov.run_prov            # all 31 provinces
  python3 -m casm_prov.run_prov 黑龙江 吉林  # a subset (names)
"""

from __future__ import annotations

import os
import sys
import time

import pandas as pd

from casm_prov.prov_simulate import run_regional
from casm_prov.prov_reader import province_files
from casm_prov import prov_output as po

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
PROV_OUT = os.path.join(OUT, "各省结果")

_BAD = ':\\/?*[]'


def _sn(name):
    """Excel sheet-title-safe: drop invalid chars, cap at 31."""
    for ch in _BAD:
        name = name.replace(ch, '每' if ch == '/' else '-')
    return name[:31]


def main(only=None):
    os.makedirs(PROV_OUT, exist_ok=True)
    t0 = time.time()
    out = run_regional(progress=lambda s: print("  ", s, "  t=%.1fs" % (time.time() - t0)),
                       only=only)

    # national summary
    nat_tabs = po.national_tables(out)
    path = os.path.join(OUT, "全国汇总.xlsx")
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in nat_tabs.items():
            df.to_excel(xw, sheet_name=_sn(name))
    print("wrote", path)

    # net-transfer matrices per key commodity
    path = os.path.join(OUT, "净调运矩阵.xlsx")
    keys = ["RICE", "WHEA", "MAIZ", "SOYS", "PIGM", "CATM", "MILK", "VEGT",
            "SOYO", "SOYM"]
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for code in keys:
            po.nrt_matrix(out, code).to_excel(xw, sheet_name=_sn(po.COMMOD_CN[code]))
    print("wrote", path)

    # per-province workbooks
    order_of = {name: order for order, name, _ in province_files()}
    for pname in out["pnames"]:
        tabs = po.province_tables(out, pname)
        fn = f"{order_of.get(pname, 0)}-{pname}.xlsx"
        p = os.path.join(PROV_OUT, fn)
        with pd.ExcelWriter(p, engine="openpyxl") as xw:
            for sheet, df in tabs.items():
                df.to_excel(xw, sheet_name=_sn(sheet))
    print(f"wrote {len(out['pnames'])} province workbooks to {PROV_OUT}")
    print("total %.1fs" % (time.time() - t0))
    return out


if __name__ == "__main__":
    only = set(sys.argv[1:]) or None
    main(only)
