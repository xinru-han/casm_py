"""Run the CASM baseline with the AGMEMOD-style land constraint.

Two runs are compared:
  BASE   no land constraint (identical to base/)
  LAND   total sown area capped at the base-year (2025) total for every
         projection year (constant sown-area-cap scenario) -- override with
         --alim.  This is not a physical-cropland/legal red-line measure.

Outputs
-------
output/land_results.csv     per-year totals: baseline TAC, ALIM, constrained
                            TAC, scarcity/rent index PLAND
output/land_by_crop.csv     per-crop sown area and producer price, both runs
"""

import argparse
import csv
import os

from casm.simulate import run_base
from casm.land import red_line
from casm.data import TBASE, TC

CASM_DIR = os.environ.get("CASM_DIR", "/root/data/CASM/CASM20260514")
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--alim", type=float, default=None,
                    help="total sown-area cap in 10k ha "
                         "(default: base-year total)")
    args = ap.parse_args()
    os.makedirs(OUT_DIR, exist_ok=True)

    print("== BASE (no land constraint) ==")
    d, cal, m, res0 = run_base(CASM_DIR, progress=lambda s: print("  " + s))

    lim = red_line(d, level=args.alim)
    print(f"== LAND (ALIM = {lim[TC[0]]:.1f} 10k ha, all projection years) ==")
    _, _, _, res1 = run_base(CASM_DIR, progress=lambda s: print("  " + s),
                             land_limit=lim)

    path = os.path.join(OUT_DIR, "land_results.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["year", "TAC_base", "ALIM", "TAC_land", "PLAND",
                    "binding"])
        for t in TC:
            tac0, tac1 = res0["TAC"][t], res1["TAC"][t]
            pl = res1["PLAND"][t]
            w.writerow([t, f"{tac0:.2f}", f"{lim[t]:.2f}", f"{tac1:.2f}",
                        f"{pl:.6f}", int(pl > 1e-8)])
    print("wrote", path)

    crops = [c for i, c in enumerate(d.C) if m.IAC[i]]
    path = os.path.join(OUT_DIR, "land_by_crop.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["year", "crop", "AC_base", "AC_land", "dAC_pct",
                    "PX_base", "PX_land", "dPX_pct"])
        for t in TC:
            for c in crops:
                i = m.cidx[c]
                a0, a1 = res0["AC"][t][i], res1["AC"][t][i]
                p0, p1 = res0["PX"][t][i], res1["PX"][t][i]
                w.writerow([t, c, f"{a0:.3f}", f"{a1:.3f}",
                            f"{(a1 / a0 - 1) * 100:.3f}" if a0 else "",
                            f"{p0:.4f}", f"{p1:.4f}",
                            f"{(p1 / p0 - 1) * 100:.3f}" if p0 else ""])
    print("wrote", path)

    print(f"\n{'year':>6} {'TAC_base':>10} {'ALIM':>10} {'TAC_land':>10} "
          f"{'PLAND':>10}")
    for t in TC:
        print(f"{t:>6} {res0['TAC'][t]:>10.1f} {lim[t]:>10.1f} "
              f"{res1['TAC'][t]:>10.1f} {res1['PLAND'][t]:>10.6f}")
    tl = TC[-1]
    print(f"\nbase-year (2025) total sown area: {float(d.TAC0[TBASE]):.1f}")
    print(f"{tl} without constraint: {res0['TAC'][tl]:.1f}, "
          f"with constraint: {res1['TAC'][tl]:.1f}, "
          f"scarcity/rent index PLAND = {res1['PLAND'][tl]:.4f}")


if __name__ == "__main__":
    main()
