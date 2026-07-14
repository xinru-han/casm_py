"""Read the 31 provincial balance-sheet workbooks (各省平衡表/*.xlsx).

Each workbook has one Chinese-named sheet per commodity with years 2015-2023
across the columns and a hierarchical row layout, e.g.

    供给量
      --产量
        ----播种面积（千公顷）
        ----单产（公斤/亩）
      --进口量                 (international imports)
      --国内净调入             (net INTER-PROVINCIAL inflow)
    需求量
      --食用消费量
      --饲用消费量
      --加工消费量             (crush for oilseeds, processing otherwise)
      --其他消费量
      --出口量                 (international exports)
      --国内净调出             (net INTER-PROVINCIAL outflow)

We extract the base year (2023) column into the model's field vocabulary and
map the Chinese sheet names onto CASM commodity codes.  Everything is returned
in the balance-sheet's native units (万吨 for quantities, 千公顷 for area).
``prov_data.py`` uses these observations to form provincial shares and applies
those shares to national CASM control totals already expressed in model units.
"""

from __future__ import annotations

import glob
import re
from pathlib import Path

import openpyxl

from casm_prov.paths import PROV_DIR

# Chinese sheet -> (CASM commodity code, kind).  kind decides how 加工消费量 is
# routed (oilseed -> crush/QDC, else processing/QDP) and which fields exist.
SHEET_MAP = {
    "稻谷": ("RICE", "crop"),
    "小麦": ("WHEA", "crop"),
    "玉米": ("MAIZ", "crop"),
    "大豆": ("SOYS", "oilseed"),
    "油菜籽": ("RAPS", "oilseed"),
    "花生": ("GRDS", "oilseed"),
    "豆粕": ("SOYM", "meal"),
    "菜籽粕": ("RAPM", "meal"),
    "花生粕": ("GRDM", "meal"),
    "大豆油": ("SOYO", "oil"),
    "菜籽油": ("RAPO", "oil"),
    "花生油": ("GRDO", "oil"),
    "猪肉": ("PIGM", "livestock"),
    "牛肉": ("CATM", "livestock"),
    "羊肉": ("SHGM", "livestock"),
    "禽肉": ("CHKM", "livestock"),
    "禽蛋": ("EGGS", "livestock"),
    "牛奶": ("MILK", "livestock"),
    "水产品": ("FISH", "livestock"),
    "蔬菜": ("VEGT", "crop"),
    "水果": ("FRTO", "crop"),
    "食糖": ("SUGA", "sugar"),
    # 粮食 is an informational aggregate (rice+wheat+maize+…); used only for
    # the province's overall grain production share, not as a commodity.
}

# stripped row label (Chinese) -> canonical field name
ROW_MAP = {
    "产量": "PRD",
    "播种面积（千公顷）": "AREA",
    "进口量": "IMP",
    "国内净调入": "NETIN",
    "食用消费量": "FOOD",
    "饲用消费量": "FEED",
    "加工消费量": "PROC",     # -> QDP (processing) or QDC (crush) by kind
    "其他消费量": "OTHER",
    "出口量": "EXP",
    "国内净调出": "NETOUT",
}

BASE_YEAR = 2023


def province_files():
    """[(order:int, name:str, path:str)] sorted by the leading file number."""
    out = []
    for p in glob.glob(str(PROV_DIR / "*.xlsx")):
        base = Path(p).name
        m = re.match(r"(\d+)-(.+)\.xlsx$", base)
        if m:
            out.append((int(m.group(1)), m.group(2), p))
    return sorted(out)


def _strip_label(v):
    if v is None:
        return None
    s = str(v).strip()
    s = s.lstrip("-").strip()          # drop the --/---- indent markers
    return s or None


def _year_col(ws):
    """Locate the column holding BASE_YEAR by scanning the header row(s)."""
    for r, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if r > 4:
            break
        for c, v in enumerate(row):
            if isinstance(v, (int, float)) and int(v) == BASE_YEAR:
                return c            # 0-based index of the 2023 column
    return None


def read_sheet(ws):
    """Return {field: value} for the 2023 column of one commodity sheet."""
    col = _year_col(ws)
    if col is None:
        return {}
    fields = {}
    for row in ws.iter_rows(values_only=True):
        lab = _strip_label(row[1] if len(row) > 1 else None)
        if lab in ROW_MAP:
            v = row[col] if len(row) > col else None
            if isinstance(v, (int, float)):
                # first occurrence wins (the balance block sits above the
                # trailing reference rows that reuse some labels)
                fields.setdefault(ROW_MAP[lab], float(v))
    return fields


def _population(wb):
    """(province_pop, national_pop) in 万人, read from any commodity sheet."""
    for name in ("稻谷", "小麦", "玉米", "粮食"):
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        col = _year_col(ws)
        if col is None:
            continue
        nat = prov = None
        for row in ws.iter_rows(values_only=True):
            lab = row[1] if len(row) > 1 else None
            lab = str(lab).strip() if lab is not None else ""
            v = row[col] if len(row) > col else None
            if not isinstance(v, (int, float)):
                continue
            if lab == "全国人口":
                nat = float(v)
            elif lab.endswith("人口"):
                prov = float(v)
        if nat and prov:
            return prov, nat
    return None, None


def read_province(path):
    """Parse one provincial workbook.

    Returns dict:
        commodities: {CODE: {field: value2023, 'kind': kind}}
        grain_share: provincial grain production / national grain production
        pop, nat_pop: 万人
    """
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    titles = {t.strip(): t for t in wb.sheetnames}
    commodities = {}
    for cn, (code, kind) in SHEET_MAP.items():
        if cn not in titles:
            continue
        fields = read_sheet(wb[titles[cn]])
        if fields:
            fields["kind"] = kind
            commodities[code] = fields

    # overall grain production share (for allocating commodities the province
    # workbook does not itemise)
    grain_share = None
    if "粮食" in titles:
        ws = wb[titles["粮食"]]
        col = _year_col(ws)
        prod = natprod = None
        for row in ws.iter_rows(values_only=True):
            lab = _strip_label(row[1] if len(row) > 1 else None)
            v = row[col] if col is not None and len(row) > col else None
            if not isinstance(v, (int, float)):
                continue
            if lab == "产量" and prod is None:
                prod = float(v)
            elif lab == "全国产量" and natprod is None:
                natprod = float(v)
        if prod and natprod:
            grain_share = prod / natprod

    pop, nat_pop = _population(wb)
    return {
        "commodities": commodities,
        "grain_share": grain_share,
        "pop": pop,
        "nat_pop": nat_pop,
    }


if __name__ == "__main__":
    for order, name, path in province_files():
        d = read_province(path)
        ncom = len(d["commodities"])
        gs = d["grain_share"]
        print(f"{order:2d} {name:6s} commodities={ncom:2d} "
              f"grain_share={gs:.4f} pop={d['pop']} nat={d['nat_pop']}"
              if gs else f"{order:2d} {name:6s} commodities={ncom}")
