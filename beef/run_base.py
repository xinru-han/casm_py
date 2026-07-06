"""Run the CASM baseline (BASE scenario, 2026-2035) and write the results.

Outputs
-------
output/3RESULTCOM_PY.XLSX   copy of the GAMS result workbook with every
                            GDXXRW-written cell replaced by the Python
                            model's numbers (layout & formulas untouched)
output/results_long.csv     the same numbers in tidy long format
                            (sheet, row, year, value) for downstream use
"""

import os
import sys
import time

import openpyxl

from casm.simulate import run_base
from casm.output import Output

CASM_DIR = os.environ.get("CASM_DIR", "/root/data/CASM/CASM20260514")
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


def write_workbook(sheets, template, dest):
    """Fill the computed values into a copy of the result workbook."""
    wb = openpyxl.load_workbook(template)  # keep formulas & formatting
    for name, df in sheets.items():
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        # header layout written by GDXXRW: row 6 = SIM, row 7 = years,
        # column J (=10) row labels from row 8
        yearcol = {}
        for c in range(11, ws.max_column + 1):
            sim = ws.cell(row=6, column=c).value
            yr = ws.cell(row=7, column=c).value
            if sim == "BASE" and yr is not None:
                yearcol[str(int(yr)) if not isinstance(yr, str) else yr] = c
        ours = {str(ix).strip().upper(): ix for ix in df.index}
        for r in range(8, ws.max_row + 1):
            label = ws.cell(row=r, column=10).value
            if label is None:
                continue
            key = str(label).strip().upper()
            if key not in ours:
                continue
            row = df.loc[ours[key]]
            for yr, c in yearcol.items():
                if yr not in df.columns:
                    continue
                v = float(row[yr])
                cell = ws.cell(row=r, column=c)
                if v != 0.0 or isinstance(cell.value, (int, float)):
                    cell.value = v
    wb.save(dest)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    t0 = time.time()
    d, cal, m, res = run_base(CASM_DIR, progress=lambda s: print("  " + s))
    out = Output(CASM_DIR, d, m, res)
    sheets = out.all_sheets()
    print(f"model solved in {time.time() - t0:.1f}s")

    dest = os.path.join(OUT_DIR, "3RESULTCOM_PY.XLSX")
    write_workbook(sheets, os.path.join(CASM_DIR, "3RESULTCOM.XLSX"), dest)
    print("wrote", dest)

    import csv
    csv_path = os.path.join(OUT_DIR, "results_long.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["sheet", "row", "year", "value"])
        for name, df in sorted(sheets.items()):
            for label in df.index:
                for yr in df.columns:
                    v = float(df.loc[label, yr])
                    if v != 0.0:
                        w.writerow([name, label, yr, repr(v)])
    print("wrote", csv_path)


if __name__ == "__main__":
    main()
