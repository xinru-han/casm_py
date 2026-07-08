# -*- coding: utf-8 -*-
"""impact_sam4 — CASM情景 → v4品种级SAM(177账户) → 全经济+分配影响。

冲击口径与impact.py一致(防重复计算): Δf = (ΔQDF+ΔQE+ΔSTV−ΔQM)×p基年,
注入国内活动账户(a-品种/a-加工业), 避免商品账户固定进口份额漏出进口替代需求。
输出: 活动产出、要素收入(含三档劳动/农地)、十类住户收入、政府税收(内生税基)。
"""
import pickle
import numpy as np
from sam4 import build_sam4
from sam4_agsplit import split_sam4, land_intensity, SUBS, SUB_COMS, Q2V
from bridge import Bridge
from costdata import build_cost_shares

# CASM商品 → SAM活动账户。Δf恒等式已净掉进口(国产吸收口径), 故注入国内活动行,
# 避免商品账户的固定进口份额把进口替代情景的需求漏到国外; 诱发环节仍走平均进口份额。
OTHER_MAP = {'PIGM': 'a-农副食品加工业', 'CATM': 'a-农副食品加工业',
             'SHGM': 'a-农副食品加工业', 'CHKM': 'a-农副食品加工业',
             'EGGS': 'a-畜牧业', 'MILK': 'a-食品制造业', 'FISH': 'a-渔业',
             'SOYO': 'a-农副食品加工业', 'RAPO': 'a-农副食品加工业',
             'GRDO': 'a-农副食品加工业', 'SOYM': 'a-农副食品加工业',
             'RAPM': 'a-农副食品加工业', 'GRDM': 'a-农副食品加工业',
             'SUGA': 'a-农副食品加工业'}
COM_TO_SUB = {c: s for s, coms in SUB_COMS.items() for c in coms}


def build(pkl='output/casm_runs.pkl'):
    S, ACC, t, hh = build_sam4()
    runs = pickle.load(open(pkl, 'rb'))
    fy = min(int(c) for c in runs['base']['RICEX'].columns)
    base_struct = Bridge.scenario_from_sheets(runs['base'], fy)
    S2, ACC2 = split_sam4(S, ACC, t, base_struct, cost_shares=build_cost_shares(),
                          land_int=land_intensity())
    # 内生: 活动+商品+trc+要素+住户+ent
    endo = [i for i, x in enumerate(ACC2)
            if x.startswith(('a-', 'c-', 'hhd')) or x in
            ('trc', 'flab-l', 'flab-m', 'flab-h', 'flnd', 'fcap', 'ent')]
    tot = S2.sum(0)[endo]
    tot = np.where(tot > 0, tot, 1.0)
    M = np.linalg.inv(np.eye(len(endo)) - S2[np.ix_(endo, endo)] / tot[None, :])
    return {'S': S2, 'ACC': ACC2, 'M': M, 'endo': endo, 'runs': runs, 'hh': hh}


def shock_vector(sys_, base, scen):
    ACC2 = sys_['ACC']
    z = np.zeros(len(sys_['endo']))
    pos = {a: k for k, a in enumerate(np.array(ACC2)[sys_['endo']])}
    detail = {}
    for c in set(list(COM_TO_SUB) + list(OTHER_MAP)):
        if c not in base or c not in scen:
            continue
        b, s = base[c], scen[c]
        p = b.get('P', 0)
        if p <= 0:
            continue
        d = ((s.get('QDF', 0) - b.get('QDF', 0)) + (s.get('QE', 0) - b.get('QE', 0))
             + (s.get('STV', 0) - b.get('STV', 0)) - (s.get('QM', 0) - b.get('QM', 0)))
        val = d * p * Q2V
        if val == 0:
            continue
        acc = f'a-{COM_TO_SUB[c]}' if c in COM_TO_SUB else OTHER_MAP[c]
        if acc in pos:
            z[pos[acc]] += val
            detail[c] = val
    return z, detail


def assess(sys_, year):
    ACC2, M, endo = sys_['ACC'], sys_['M'], sys_['endo']
    base = Bridge.scenario_from_sheets(sys_['runs']['base'], year)
    scen = Bridge.scenario_from_sheets(sys_['runs']['scen'], year)
    z, detail = shock_vector(sys_, base, scen)
    dy = M @ z
    names = np.array(ACC2)[endo]
    get = lambda a: float(dy[list(names).index(a)]) if a in names else 0.0
    res = {
        'detail': detail,
        'dX_act': {a[2:]: float(v) for a, v in zip(names, dy) if a.startswith('a-')},
        'dFactor': {a: get(a) for a in ('flab-l', 'flab-m', 'flab-h', 'flnd', 'fcap')},
        'dHH': {a: get(a) for a in names if a.startswith('hhd')},
    }
    return res


def report(res, year, scen_name):
    L = [f'# v4品种级SAM影响评估: {scen_name} ({year})']
    L.append('\n冲击(亿元): ' + ', '.join(f'{c} {v/1e4:+.0f}' for c, v in
                                          sorted(res['detail'].items(), key=lambda kv: -abs(kv[1]))
                                          if abs(v) > 1e3))
    top = sorted(res['dX_act'].items(), key=lambda kv: -abs(kv[1]))[:10]
    L.append('\n活动产出变化(前10, 亿元):')
    for a, v in top:
        L.append(f'- {a}: {v/1e4:+.1f}')
    f = res['dFactor']
    L.append(f"\n要素收入(亿元): 低技能劳动 {f['flab-l']/1e4:+.1f} / 中 {f['flab-m']/1e4:+.1f} "
             f"/ 高 {f['flab-h']/1e4:+.1f} / 农地 {f['flnd']/1e4:+.1f} / 资本 {f['fcap']/1e4:+.1f}")
    L.append('\n十类住户收入(亿元):')
    L.append('| 分位 | 城镇 | 农村 |')
    L.append('|---|---|---|')
    for q in range(1, 6):
        L.append(f"| Q{q} | {res['dHH'].get(f'hhd-u{q}',0)/1e4:+.2f} "
                 f"| {res['dHH'].get(f'hhd-r{q}',0)/1e4:+.2f} |")
    u = sum(v for k, v in res['dHH'].items() if 'u' in k)
    r = sum(v for k, v in res['dHH'].items() if 'r' in k)
    L.append(f'\n城乡合计: 城镇 {u/1e4:+.1f}亿 / 农村 {r/1e4:+.1f}亿')
    return '\n'.join(L)


if __name__ == '__main__':
    import sys as _s
    pkl = _s.argv[1] if len(_s.argv) > 1 else 'output/casm_runs.pkl'
    yr = int(_s.argv[2]) if len(_s.argv) > 2 else 2035
    sys_ = build(pkl)
    res = assess(sys_, yr)
    md = report(res, yr, sys_['runs'].get('scen_name', 'scenario'))
    print(md)
    with open(f'output/impact_v4sam_{yr}.md', 'w') as f:
        f.write(md)
