"""Run the Python CASM baseline and compare every output table against the
numbers GAMS wrote into 3RESULTCOM.XLSX."""

import sys
import numpy as np
import openpyxl

from casm.simulate import run_base
from casm.output import Output

CASM_DIR = "/root/data/CASM/CASM20260514"


def read_template_sheet(ws):
    """Return {(label, year): value} for the GDXXRW block anchored at J6."""
    rows = list(ws.iter_rows(min_row=1, max_row=ws.max_row,
                             max_col=60, values_only=True))
    if len(rows) < 7:
        return {}
    years = {}
    for cidx in range(10, 60):  # K.. (0-based 10)
        sim = rows[5][cidx] if cidx < len(rows[5]) else None
        yr = rows[6][cidx] if cidx < len(rows[6]) else None
        if sim == "BASE" and yr is not None:
            years[cidx] = str(int(yr)) if not isinstance(yr, str) else yr
    out = {}
    for r in range(7, len(rows)):
        label = rows[r][9]  # column J
        if label is None or not str(label).strip():
            continue
        label = str(label).strip().upper()
        for cidx, yr in years.items():
            v = rows[r][cidx] if cidx < len(rows[r]) else None
            if isinstance(v, (int, float)):
                out[(label, yr)] = float(v)
    return out


def main():
    d, cal, m, res = run_base(CASM_DIR, progress=lambda s: print("  ", s))
    out = Output(CASM_DIR, d, m, res)
    sheets = out.all_sheets()

    wb = openpyxl.load_workbook(f"{CASM_DIR}/3RESULTCOM.XLSX",
                                read_only=True, data_only=True)
    worst = []
    total = 0
    for name, df in sorted(sheets.items()):
        if name not in wb.sheetnames:
            print(f"{name}: sheet missing in template")
            continue
        ref = read_template_sheet(wb[name])
        if not ref:
            print(f"{name}: no reference values")
            continue
        ours = {}
        for label in df.index:
            for yr in df.columns:
                ours[(label.upper(), yr)] = df.loc[label, yr]
        maxabs = maxrel = 0.0
        nch = 0
        bad = None
        for key, refv in ref.items():
            if key not in ours:
                continue
            v = ours[key]
            da = abs(v - refv)
            dr = da / max(abs(refv), 1e-6)
            nch += 1
            if da > maxabs:
                maxabs = da
            if dr > maxrel and da > 1e-6:
                maxrel, bad = dr, (key, refv, v)
        total += nch
        status = "OK " if (maxabs < 5e-3 or maxrel < 1e-6) else "DIFF"
        line = f"{status} {name:6s} cells={nch:4d} max|d|={maxabs:.2e} maxrel={maxrel:.2e}"
        if bad and maxrel > 1e-6 and maxabs > 5e-3:
            line += f"  worst {bad[0]} ref={bad[1]:.4f} got={bad[2]:.4f}"
            worst.append(name)
        print(line)
    print(f"\ncompared {total} cells; sheets with differences: {worst or 'none'}")


if __name__ == "__main__":
    main()
