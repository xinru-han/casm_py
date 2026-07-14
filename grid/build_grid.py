"""Build the China 5-arcmin crop-competition grid from SPAM + GAEZ v4.

For the four gridded crops (rice, wheat, maize, soybean) each cropland
cell gets:
  * L_grid   -- land currently in the 4 crops (SPAM physical area, ha)
  * A0[c]    -- SPAM base physical area of crop c in the cell (ha)
  * yx[c]    -- GAEZ attainable yield of crop c (kg/ha), the productivity
                / comparative-advantage signal
  * si[c]    -- GAEZ suitability index (0-9), kept for reference

The output griddata/china_grid.npz is consumed by casm.gridalloc.  SPAM
and GAEZ share the same 5-arcmin global grid (2160x4320, EPSG:4326,
-180..180 / -90..90), so the layers stack cell-for-cell with no
resampling.

Run once:  python3 build_grid.py
"""

import json
import os

import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin

import glob

HERE = os.path.dirname(os.path.abspath(__file__))
GRID_DATA = os.path.join(HERE, "griddata")
# SPAM physical-area GeoTIFFs; prefer SPAM2020 V2r2, fall back to SPAM2010.
_SPAM_CANDIDATES = (
    "/root/data/数据/SPAM2020/spam2020V2r2_global_physical_area",
    "/root/data/CASM/grid_data/spam/spam2010_phys/spam2010_phys",
    "/root/data/CASM/grid_data/spam/spam2010_phys",
)
SPAM_DIR = os.environ.get(
    "SPAM_DIR",
    next((p for p in _SPAM_CANDIDATES if os.path.isdir(p)), _SPAM_CANDIDATES[0]),
)
GAEZ_DIR = os.environ.get(
    "GAEZ_DIR",
    "/root/data/数据/食物消费调查数据/处理后的data/gaez_intermediate/"
    "gaez_cache/CRUTS32/Hist/8110",
)
COUNTRIES = os.path.join("/root/data/CASM/grid_data", "ne_countries.geojson")
ADMIN1 = os.path.join("/root/data/CASM/grid_data", "ne_admin1.geojson")

# CASM crop code -> (SPAM tile code, GAEZ yield tile, GAEZ suitability tile)
CROPS = {
    "RICE": ("RICE", "yxHr_rcw.tif", "siHr_rcw.tif"),
    "WHEA": ("WHEA", "yxHr_whe.tif", "siHr_whe.tif"),
    "MAIZ": ("MAIZ", "yxHr_mze.tif", "siHr_mze.tif"),
    "SOYS": ("SOYB", "yxHr_soy.tif", "siHr_soy.tif"),
}
RES = 1.0 / 12.0
W, H = 4320, 2160


def spam_path(code):
    """Locate a SPAM 'all-technology' physical-area tile for `code`,
    matching both the SPAM2020 (spam2020_V2r2_global_A_MAIZ_A.tif) and
    SPAM2010 (spam2010V2r0_global_A_MAIZ_A.tif) filename patterns."""
    hits = sorted(glob.glob(os.path.join(SPAM_DIR, f"*_A_{code}_A.tif")))
    if not hits:
        raise FileNotFoundError(f"{code} in {SPAM_DIR}")
    return hits[0]


def all_spam_codes():
    """Every crop code present as an all-tech tile in SPAM_DIR."""
    codes = set()
    for p in glob.glob(os.path.join(SPAM_DIR, "*_A_*_A.tif")):
        base = os.path.basename(p)
        codes.add(base.rsplit("_A_", 1)[1].rsplit("_A.tif", 1)[0])
    return sorted(codes)


def read(path):
    with rasterio.open(path) as s:
        expected_transform = from_origin(-180, 90, RES, RES)
        if s.shape != (H, W) or s.crs is None or s.crs.to_epsg() != 4326 \
                or not s.transform.almost_equals(expected_transform):
            raise ValueError(
                f"raster is not on the expected 5-arcmin global grid: {path}"
            )
        a = s.read(1).astype(np.float64)
        nd = s.nodata
    if nd is not None:
        a[a == nd] = 0.0
    a[~np.isfinite(a)] = 0.0
    return a


def china_mask():
    with open(COUNTRIES, encoding="utf-8") as f:
        d = json.load(f)
    geom = [f["geometry"] for f in d["features"]
            if (f["properties"].get("NAME") or f["properties"].get("ADMIN"))
            == "China"][0]
    tr = from_origin(-180, 90, RES, RES)
    return rasterize([(geom, 1)], out_shape=(H, W), transform=tr, fill=0,
                     dtype="uint8", all_touched=True).astype(bool)


def province_raster():
    """id raster of China provinces (0 = none) plus the id->name list."""
    if not os.path.exists(ADMIN1):
        return None, None
    with open(ADMIN1, encoding="utf-8") as f:
        d = json.load(f)
    ch = [f for f in d["features"]
          if (f["properties"].get("admin") or f["properties"].get("iso_a2"))
          in ("China", "CN")]
    names, shapes = [], []
    for i, f in enumerate(sorted(ch, key=lambda f: f["properties"].get("name")
                                 or "")):
        nm = f["properties"].get("name") or f["properties"].get("name_en")
        names.append(nm)
        shapes.append((f["geometry"], i + 1))
    tr = from_origin(-180, 90, RES, RES)
    ids = rasterize(shapes, out_shape=(H, W), transform=tr, fill=0,
                    dtype="int16", all_touched=True)
    return ids, names


def main():
    os.makedirs(GRID_DATA, exist_ok=True)
    print(f"SPAM source: {SPAM_DIR}")
    mask = china_mask()
    print(f"China cells in mask: {mask.sum()}")

    # SPAM physical area of the 4 gridded crops (ha per cell)
    A0 = {c: read(spam_path(CROPS[c][0])) for c in CROPS}
    L_grid = sum(A0.values())               # land in the 4 crops
    crop_present = L_grid > 0
    sel = mask & crop_present               # China cells with any of the 4
    print(f"China cells with rice/wheat/maize/soy: {int(sel.sum())}")

    rows, cols = np.where(sel)
    tr = from_origin(-180, 90, RES, RES)
    lon = -180 + (cols + 0.5) * RES
    lat = 90 - (rows + 0.5) * RES

    prov_ids, prov_names = province_raster()
    out = {
        "row": rows.astype(np.int32), "col": cols.astype(np.int32),
        "lat": lat, "lon": lon,
        "L_grid": L_grid[sel],
        "crops": np.array(list(CROPS.keys())),
    }
    if prov_ids is not None:
        out["prov_id"] = prov_ids[sel].astype(np.int16)
        out["prov_names"] = np.array(prov_names)
    for c in CROPS:
        out[f"A0_{c}"] = A0[c][sel]
        yx = read(os.path.join(GAEZ_DIR, CROPS[c][1]))
        si = read(os.path.join(GAEZ_DIR, CROPS[c][2]))
        out[f"yx_{c}"] = yx[sel]
        out[f"si_{c}"] = si[sel]

    # All-SPAM-crop area within the selected four-crop cells, for reporting.
    total = np.zeros((H, W))
    for code in all_spam_codes():
        total += read(spam_path(code))
    out["cropland_all"] = total[sel]

    path = os.path.join(GRID_DATA, "china_grid.npz")
    np.savez_compressed(path, **out)
    n = int(sel.sum())
    print(f"wrote {path}  ({n} cells)")
    tot_ha = out["L_grid"].sum()
    print(f"total land in 4 crops: {tot_ha/1e4:.1f} 10k ha "
          f"(= {tot_ha/1e6:.2f} Mha)")
    for c in CROPS:
        print(f"  {c}: SPAM area {out['A0_'+c].sum()/1e4:8.1f} 10k ha, "
              f"mean attainable yield "
              f"{np.average(out['yx_'+c], weights=out['A0_'+c]+1):.0f} kg/ha")


if __name__ == "__main__":
    main()
