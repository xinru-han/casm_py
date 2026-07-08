# -*- coding: utf-8 -*-
"""跑CASM基线+大豆扩种情景, 存两套商品表供impact.py使用。"""
import sys, pickle
sys.path.insert(0, '/root/data/CASM/casm_py/base')
from casm.simulate import run_base
from casm.output import Output

CASM_DIR = '/root/data/CASM/CASM20260514'

print('== 基线 ==', flush=True)
d, cal, m, res = run_base(CASM_DIR, progress=lambda *a: None)
base_sheets = Output(CASM_DIR, d, m, res).all_sheets()

print('== 情景: 大豆面积增长率+8%/年, 玉米-1%/年 (2026-2035) ==', flush=True)
go = {"AAGR0": {**{("SOYS", str(y)): 8.0 for y in range(2026, 2036)},
                **{("MAIZ", str(y)): -1.0 for y in range(2026, 2036)}}}
d2, cal2, m2, res2 = run_base(CASM_DIR, progress=lambda *a: None, growth_overrides=go)
scen_sheets = Output(CASM_DIR, d2, m2, res2).all_sheets()

with open('/root/data/CASM/io_impact/output/casm_runs.pkl', 'wb') as f:
    pickle.dump({'base': base_sheets, 'scen': scen_sheets,
                 'scen_name': '大豆扩种(面积+8%/年)·玉米-1%/年'}, f)
print('saved output/casm_runs.pkl')
