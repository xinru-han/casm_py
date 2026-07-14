"""Run the Python CASM baseline and compare every output table against the
numbers GAMS wrote into 3RESULTCOM.XLSX."""

import os
import numpy as np
import openpyxl

from casm.simulate import run_base
from casm.output import Output

CASM_DIR = os.environ.get("CASM_DIR", "/root/data/CASM/CASM20260514")
EXPECTED_REFERENCE_CELLS = 8798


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
    failures = set()
    total = total_ref = 0
    try:
        for name, df in sorted(sheets.items()):
            if name not in wb.sheetnames:
                print(f"{name}: sheet missing in template")
                failures.add(name)
                continue
            ref = read_template_sheet(wb[name])
            if not ref:
                print(f"{name}: no reference values")
                failures.add(name)
                continue
            total_ref += len(ref)
            ours = {}
            for label in df.index:
                for yr in df.columns:
                    ours[(label.upper(), yr)] = df.loc[label, yr]
            missing = sorted(set(ref) - set(ours))
            maxabs = maxrel = 0.0
            nonfinite = 0
            nch = 0
            bad = None
            for key, refv in ref.items():
                if key not in ours:
                    continue
                v = ours[key]
                if not np.isfinite(refv) or not np.isfinite(v):
                    nonfinite += 1
                    bad = (key, refv, v)
                    nch += 1
                    continue
                da = abs(v - refv)
                dr = da / max(abs(refv), 1e-6)
                nch += 1
                if da > maxabs:
                    maxabs = da
                if dr > maxrel and da > 1e-6:
                    maxrel, bad = dr, (key, refv, v)
            total += nch
            different = nonfinite > 0 or (maxabs >= 5e-3 and maxrel >= 1e-6)
            status = "OK " if not missing and not different else "DIFF"
            line = (f"{status} {name:6s} cells={nch:4d}/{len(ref):4d} "
                    f"max|d|={maxabs:.2e} maxrel={maxrel:.2e}")
            if missing:
                line += f"  missing={len(missing)} first={missing[0]}"
                failures.add(name)
            if nonfinite:
                line += f"  nonfinite={nonfinite}"
                failures.add(name)
            if bad and different:
                line += f"  worst {bad[0]} ref={bad[1]:.4f} got={bad[2]:.4f}"
                failures.add(name)
            print(line)
    finally:
        wb.close()
    if total != total_ref or total_ref != EXPECTED_REFERENCE_CELLS:
        failures.add("<cell-count>")
    failed = sorted(failures)
    print(f"\ncompared {total}/{total_ref} reference cells; "
          f"sheets with differences: {failed or 'none'}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
