"""Run the SILK-MGA baseline and write tidy results.

Outputs (in ./output/):
  silk_results_long.csv  — long format: commodity, region, year, variable, value
  silk_benchmark.txt     — 2023 base-year replication check
"""

import os
import csv
import math

from silk.simulate import run_baseline

SILK_DIR = os.environ.get("SILK_DIR",
                          "/root/data/CASM/SILK Model/baseline/2027")
OUT = os.path.join(os.path.dirname(__file__), "output")

# variables to export
EXPORT = ["PRD", "CON", "AHV", "YLD", "FOO", "FEE", "CRU", "EXP", "IMP",
          "EST", "PDOM", "PCN", "PRF"]


def main():
    os.makedirs(OUT, exist_ok=True)
    d, c, m, res = run_baseline(SILK_DIR, progress=print)

    # benchmark check — restore base-year exogenous state first (the recursive
    # loop left the model pointing at the final projection year)
    m.set_year(d.base)
    rep, _ = m.benchmark()
    with open(os.path.join(OUT, "silk_benchmark.txt"), "w",
              encoding="utf-8") as fh:
        fh.write("SILK 2023 benchmark replication — max abs deviation:\n")
        for k, v in rep.items():
            fh.write(f"  {k:14s} {v:.3e}\n")
    if not rep or not all(math.isfinite(v) for v in rep.values()) \
            or max(rep.values()) > 1e-7:
        raise RuntimeError(f"SILK benchmark replication failed: {rep}")

    # long-format results
    inv = {v: k for k, v in d.ii.items()}
    path = os.path.join(OUT, "silk_results_long.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["commodity", "region", "year", "variable", "value"])
        for year, v in res.items():
            for var in EXPORT:
                arr = v.get(var)
                if arr is None:
                    continue
                if arr.ndim == 1:            # world price PRF (nI,)
                    for i in range(d.nI):
                        if abs(arr[i]) > 1e-12:
                            w.writerow([inv[i], "WLD", year, var,
                                        f"{arr[i]:.6g}"])
                    continue
                for i in range(d.nI):
                    for r in range(d.nR):
                        val = arr[i, r]
                        if abs(val) > 1e-9:
                            w.writerow([inv[i], d.R[r], year, var,
                                        f"{val:.6g}"])
    print(f"\nwrote {path}")
    print("benchmark:", rep)


if __name__ == "__main__":
    main()
