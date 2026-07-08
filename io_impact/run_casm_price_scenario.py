# -*- coding: utf-8 -*-
"""价格情景: 大豆进口价+15%/年(2026-2030), 验证价格通道。"""
import sys, pickle
sys.path.insert(0, '/root/data/CASM/casm_py/base')
from casm.simulate import run_base
from casm.output import Output
CASM_DIR = '/root/data/CASM/CASM20260514'
d, cal, m, res = run_base(CASM_DIR, progress=lambda *a: None)
base_sheets = Output(CASM_DIR, d, m, res).all_sheets()
go = {"PWMGR0": {("SOYS", str(y)): 15.0 for y in range(2026, 2031)}}
d2, cal2, m2, res2 = run_base(CASM_DIR, progress=lambda *a: None, growth_overrides=go)
scen_sheets = Output(CASM_DIR, d2, m2, res2).all_sheets()
with open('/root/data/CASM/io_impact/output/casm_runs_price.pkl', 'wb') as f:
    pickle.dump({'base': base_sheets, 'scen': scen_sheets,
                 'scen_name': '大豆进口价冲击(+15%/年, 2026-2030)'}, f)
print('saved')
