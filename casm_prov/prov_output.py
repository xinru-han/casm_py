"""Reporting for the regional (provincial) CASM run.

Produces, from ``run_regional``'s result dict:
  * per-province indicator tables (commodity x year), incl. the endogenous
    net interprovincial transfer 净调运
    (= QDT_p + QE_p - QX_p - QM_p, +ve = net inflow);
  * national pool aggregates;
  * per-commodity 净调运 matrices (province x year).

Everything is a pandas DataFrame so the driver can dump to .xlsx.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from casm_prov.paths import BASE_PY, add_code_path

add_code_path(BASE_PY)

from casm.data import TBASE, TC

YEARS = [TBASE] + list(TC)          # 2025(base) .. 2035

# commodities surfaced in the per-province tables (code -> 中文)
COMMOD_CN = {
    "RICE": "稻谷", "WHEA": "小麦", "MAIZ": "玉米", "SOYS": "大豆",
    "RAPS": "油菜籽", "GRDS": "花生", "SOYO": "大豆油", "RAPO": "菜籽油",
    "GRDO": "花生油", "SOYM": "豆粕", "RAPM": "菜籽粕", "GRDM": "花生粕",
    "PIGM": "猪肉", "CATM": "牛肉", "SHGM": "羊肉", "CHKM": "禽肉",
    "EGGS": "禽蛋", "MILK": "牛奶", "FISH": "水产品", "VEGT": "蔬菜",
    "FRTO": "水果", "SUGA": "食糖",
}

# indicator sheet -> (result key, 中文名, unit, transform)
INDICATORS = [
    ("PROD",   "QX",    "产量(万吨)",       1.0),
    ("AREA",   "AC",    "播种面积(万公顷)", 1.0),
    ("YIELD",  "YC",    "单产(公斤/公顷)",  1000.0),
    ("DOMD",   "QDT",   "国内总需求(万吨)", 1.0),
    ("NRT",    None,    "净调运(万吨,+调入)", 1.0),   # special
    ("FOOD",   "QDF",   "食用消费(万吨)",   1.0),
    ("PFOOD",  "QDFPC", "人均食用(公斤)",   1.0),
    ("FEED",   "QDL",   "饲用消费(万吨)",   1.0),
    ("PROC",   "QDP",   "加工消费(万吨)",   1.0),
    ("CRUSH",  "QDC",   "压榨消费(万吨)",   1.0),
    ("OTHER",  "QDO",   "其他消费(万吨)",   1.0),
]


def _codes(C):
    return [c for c in COMMOD_CN if c in C]


def province_tables(out, pname):
    """dict sheet_name -> DataFrame(index=中文品种, columns=YEARS)."""
    C = out["C"]
    idx = {c: i for i, c in enumerate(C)}
    rp = out["res_prov"][pname]
    nrt = out["nrt"][pname]
    codes = _codes(C)
    tables = {}
    for key, rk, cn, scale in INDICATORS:
        rows = {}
        for c in codes:
            i = idx[c]
            if key == "NRT":
                vals = [nrt[t][i] for t in YEARS]
            else:
                vals = [rp[rk][t][i] * scale for t in YEARS]
            rows[COMMOD_CN[c]] = vals
        tables[cn] = pd.DataFrame(rows, index=YEARS).T
    return tables


def national_tables(out):
    """National pool aggregates: production, demand, net international trade,
    and national prices (commodity x year)."""
    C = out["C"]
    idx = {c: i for i, c in enumerate(C)}
    rn = out["res_nat"]
    codes = _codes(C)
    prod, dom, netimp, price = {}, {}, {}, {}
    for c in codes:
        i = idx[c]
        prod[COMMOD_CN[c]] = [rn["QX"][t][i] for t in YEARS]
        dom[COMMOD_CN[c]] = [rn["QDT"][t][i] for t in YEARS]
        netimp[COMMOD_CN[c]] = [rn["QM"][t][i] - rn["QE"][t][i] for t in YEARS]
        price[COMMOD_CN[c]] = [rn["px"][t][i] for t in YEARS]
    return {
        "全国产量(万吨)": pd.DataFrame(prod, index=YEARS).T,
        "全国国内需求(万吨)": pd.DataFrame(dom, index=YEARS).T,
        "全国净进口(万吨)": pd.DataFrame(netimp, index=YEARS).T,
        "全国价格(元/吨)": pd.DataFrame(price, index=YEARS).T,
    }


def nrt_matrix(out, code):
    """净调运 matrix for one commodity: index=province, columns=YEARS."""
    C = out["C"]
    i = {c: k for k, c in enumerate(C)}[code]
    rows = {p: [out["nrt"][p][t][i] for t in YEARS] for p in out["pnames"]}
    df = pd.DataFrame(rows, index=YEARS).T
    df.loc["全国合计(数值误差应≈0)"] = df.sum(axis=0)
    return df
