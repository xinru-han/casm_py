"""Run CASM with the 5-arcmin gridded land-competition block and show,
for a soybean-support scenario, where soybean expands and what it
displaces -- the "面积扩大来自哪些地区" question the national model
cannot answer.

Three runs:
  NAT    national CASM (area from the EAP response, no grid)
  GRID   grid baseline (rice/wheat/maize/soy area from the spatial block)
  SOY    grid + a soybean producer-support premium (default +25%)

Outputs (output/):
  grid_national.csv     national sown area by crop, all three runs, by year
  grid_by_province.csv  final-year per-province soy/maize/... area,
                        GRID vs SOY, so the reallocation is mappable
  grid_by_cell.csv      final-year per-cell area of the 4 crops, GRID vs SOY
"""

import argparse
import csv
import os

import numpy as np

from casm.simulate import run_base
from casm.gridalloc import GRIDDED
from casm.data import TC

CASM_DIR = os.environ.get("CASM_DIR", "/root/data/CASM/CASM20260514")
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


def cell_areas(m, res, t):
    """per-cell sown area (10k ha) of the 4 crops in year t, shape (K,4)."""
    px = res["PX"][t][m.i_grid]
    return m.grid.cell_area(px)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--soy-premium", type=float, default=0.25,
                    help="soybean producer-support premium (default 0.25)")
    args = ap.parse_args()
    os.makedirs(OUT_DIR, exist_ok=True)
    tl = TC[-1]

    print("== NAT  (national CASM, no grid) ==")
    dN, _, mN, resN = run_base(CASM_DIR, progress=lambda s: print("  " + s))

    print("== GRID (spatial land competition) ==")
    dG, _, mG, resG = run_base(CASM_DIR, use_grid=True,
                               progress=lambda s: print("  " + s))

    print(f"== SOY  (grid + soybean support +{args.soy_premium:.0%}) ==")
    _, _, mS, resS = run_base(CASM_DIR, use_grid=True,
                              grid_kwargs={"premium": {"SOYS": args.soy_premium}},
                              progress=lambda s: print("  " + s))

    # 1) national areas, all three runs
    path = os.path.join(OUT_DIR, "grid_national.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["year", "crop", "AC_nat", "AC_grid", "AC_soy"])
        for t in TC:
            for c in GRIDDED:
                i = mN.cidx[c]
                w.writerow([t, c, f"{resN['AC'][t][i]:.1f}",
                            f"{resG['AC'][t][i]:.1f}", f"{resS['AC'][t][i]:.1f}"])
    print("wrote", path)

    # 2) per-cell final-year area, GRID vs SOY
    aG = cell_areas(mG, resG, tl)
    aS = cell_areas(mS, resS, tl)
    g = mG.grid
    path = os.path.join(OUT_DIR, "grid_by_cell.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        head = ["lon", "lat", "prov"]
        for c in GRIDDED:
            head += [f"{c}_grid", f"{c}_soy", f"{c}_d"]
        w.writerow(head)
        pn = g.prov_names
        for k in range(g.L.size):
            pid = int(g.prov_id[k]) if g.prov_id is not None else 0
            prov = pn[pid - 1] if (pn and 1 <= pid <= len(pn)) else "UNASSIGNED"
            row = [f"{g.lon[k]:.4f}", f"{g.lat[k]:.4f}", prov]
            for j in range(len(GRIDDED)):
                row += [f"{aG[k, j]:.4f}", f"{aS[k, j]:.4f}",
                        f"{aS[k, j] - aG[k, j]:.4f}"]
            w.writerow(row)
    print("wrote", path)

    # 3) per-province reallocation (final year)
    path = os.path.join(OUT_DIR, "grid_by_province.csv")
    prov_rows = []
    if g.prov_id is not None:
        pn = g.prov_names
        provinces = [(pid, pn[pid - 1]) for pid in range(1, len(pn) + 1)]
        if (g.prov_id == 0).any():
            provinces.append((0, "UNASSIGNED"))
        for pid, name in provinces:
            sel = g.prov_id == pid
            if not sel.any():
                continue
            rec = {"prov": name}
            for j, c in enumerate(GRIDDED):
                rec[c + "_grid"] = aG[sel, j].sum()
                rec[c + "_d"] = (aS[sel, j] - aG[sel, j]).sum()
            prov_rows.append(rec)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            head = ["prov"] + [f"{c}_grid" for c in GRIDDED] \
                + [f"{c}_d" for c in GRIDDED]
            w = csv.writer(f)
            w.writerow(head)
            for r in prov_rows:
                w.writerow([r["prov"]] + [f"{r[c+'_grid']:.2f}" for c in GRIDDED]
                           + [f"{r[c+'_d']:.2f}" for c in GRIDDED])
        print("wrote", path)

    # ---- console summary ------------------------------------------------
    print(f"\n=== national sown area {tl} (10k ha) ===")
    print(f"{'crop':>6} {'NAT':>9} {'GRID':>9} {'SOY':>9} {'SOY-GRID':>9}")
    for c in GRIDDED:
        i = mN.cidx[c]
        n, gg, s = resN["AC"][tl][i], resG["AC"][tl][i], resS["AC"][tl][i]
        print(f"{c:>6} {n:>9.1f} {gg:>9.1f} {s:>9.1f} {s-gg:>+9.1f}")

    dsoy = aS[:, GRIDDED.index("SOYS")] - aG[:, GRIDDED.index("SOYS")]
    print(f"\nnational soybean area change: "
          f"{dsoy.sum():+.1f} 10k ha "
          f"({dsoy.sum()/resG['AC'][tl][mG.cidx['SOYS']]*100:+.1f}%)")
    if prov_rows:
        top = sorted(prov_rows, key=lambda r: -r["SOYS_d"])[:6]
        print("\ntop provinces gaining soybean (10k ha) and what they lose:")
        for r in top:
            disp = min(((r[c + "_d"], c) for c in GRIDDED if c != "SOYS"))
            print(f"  {r['prov']:<14} SOY {r['SOYS_d']:+6.2f}   "
                  f"(mainly displaces {disp[1]} {disp[0]:+.2f})")
    # concentration: share of expansion in top decile of soy-suitable cells
    order = np.argsort(-g.yx[:, GRIDDED.index("SOYS")])
    d10 = int(0.1 * g.L.size)
    conc = dsoy[order[:d10]].clip(min=0).sum() / max(dsoy.clip(min=0).sum(), 1e-9)
    print(f"\nshare of soybean expansion landing in the top-10% "
          f"most GAEZ-suitable cells: {conc*100:.0f}%")


if __name__ == "__main__":
    main()
