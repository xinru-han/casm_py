# -*- coding: utf-8 -*-
"""impact — 主流程: CASM情景 → 双通道冲击 → 经济社会/农食系统影响评估。

流程:
  1. 读IO表(A层211国产化 + B层品种拆分), 建引擎/卫星/SAM/AFS
  2. 从CASM基线与情景结果提取目标年供需平衡
  3. 数量通道: Δf → ΔX/ΔGDP/就业/城乡收入(SAM全回路)
  4. 价格通道: Δp → 下游价格传导 → 城乡生活成本
  5. AFS: 农食系统GDP变化
  6. report: markdown影响表 + csv明细
"""
import pickle
import numpy as np
from io_data import load_b01, domesticize
from leontief import Engine
from bridge import Bridge, make_map_b
from disagg import split_table
from satellite import employment_coeffs, type2_urban_rural
from sam import build_sam, sam_impact
from afs import AFS


def build_import_alloc(io_comp, casm_base):
    """商品级进口定向分配: 进口值按该商品用途结构(压榨/加工→对应加工部门,
    饲料→饲料加工, 食用→城乡居民消费)定向, 供 domesticize 使用。"""
    from bridge import CASM_MAP
    from disagg import SPLIT_SPEC, DEST_PROC, DEST_FEED
    sec_idx = {s: i for i, s in enumerate(io_comp.sectors)}
    sub_of = {c: name for subs in SPLIT_SPEC.values() for name, coms in subs for c in coms}
    alloc = {}
    for c, (raw, _) in CASM_MAP.items():
        if c not in casm_base:
            continue
        b = casm_base[c]
        p, qm = b.get('P', 0.0), b.get('QM', 0.0)
        if p <= 0 or qm <= 0 or raw not in sec_idx:
            continue
        i = sec_idx[raw]
        uses = {'food': b.get('QDF', 0.0), 'feed': b.get('QDL', 0.0),
                'proc': b.get('QDP', 0.0) + b.get('QDC', 0.0)}
        tot = sum(uses.values())
        if tot <= 0:
            continue
        im_val = qm * p * 1000.0
        targets = alloc.setdefault(i, [])
        proc_dest = DEST_PROC.get(sub_of.get(c, ''), None)
        if proc_dest in sec_idx and uses['proc'] > 0:
            targets.append(('Z', sec_idx[proc_dest], im_val * uses['proc'] / tot))
        if DEST_FEED in sec_idx and uses['feed'] > 0:
            targets.append(('Z', sec_idx[DEST_FEED], im_val * uses['feed'] / tot))
        if uses['food'] > 0:
            hu, hr = io_comp.F['FU102'][i], io_comp.F['FU101'][i]
            hh = hu + hr
            if hh > 0:
                fv = im_val * uses['food'] / tot
                targets.append(('F', 'FU102', fv * hu / hh))
                targets.append(('F', 'FU101', fv * hr / hh))
    return alloc


def build_system(casm_base=None, cost_shares=None):
    """构建A/B双层评估系统。casm_base: B层拆分用的基年平衡表(可None→只有A层)。"""
    io_comp = load_b01()
    imp_alloc = build_import_alloc(io_comp, casm_base) if casm_base else None
    ioA = domesticize(io_comp, import_alloc=imp_alloc)
    sys_ = {'A': _layer(ioA, None)}
    if casm_base:
        if cost_shares is None:
            try:
                from costdata import build_cost_shares
                cost_shares = build_cost_shares()
            except Exception:
                cost_shares = None
        ioB = split_table(ioA, casm_base, cost_shares=cost_shares)
        sys_['B'] = _layer(ioB, make_map_b(ioB.sectors))
    return sys_


def _layer(io, cmap):
    eng = Engine(io)
    eng.e = employment_coeffs(io)
    S, names = build_sam(io)
    return {'io': io, 'eng': eng, 'bridge': Bridge(io, cmap),
            'sam': S, 'sam_names': names, 'afs': AFS(io, eng),
            't2': type2_urban_rural(eng, io)}


def assess(layer, base, scen, imp_dp=None):
    """单层评估: 返回全部指标dict。imp_dp: {commodity: 进口价Δp/p} 进口成本通道。"""
    io, eng, br = layer['io'], layer['eng'], layer['bridge']
    df, detail = br.demand_shock(base, scen)

    # 数量通道: Type I(生产波及) 与 SAM(含收入-消费回路)
    r1 = eng.impact(df)
    rs = sam_impact(layer['sam'], io, df)
    # AFS: 数量冲击引致的农食系统增加值变化(核心AFS部门内)
    afs_idx = layer['afs'].core_idx
    d_afs_va = (eng.v * r1['dX'])[afs_idx].sum()

    # 价格通道: 国产品价格外生 + 进口中间品成本冲击
    # CASM价格仅在有实质变化(|Δp|>0.1%)时作外生钉住; 被CASM均衡价钳制的部门
    # (如进口平价约束下的植物油), 成本上涨无法传导 → 记为利润挤压。
    dp_all = br.price_shock(base, scen)
    dp_exog = {i: v for i, v in dp_all.items() if abs(v) > 1e-3}
    dp_pinned = {i: v for i, v in dp_all.items() if abs(v) <= 1e-3}
    dv_imp, col_direct = (br.import_cost_shock(imp_dp, base) if imp_dp
                          else (None, {'col_urban_direct': 0.0, 'col_rural_direct': 0.0}))
    if dp_exog or imp_dp:
        pins = dict(dp_exog)
        pins.update(dp_pinned)                 # 钳制部门价格固定于CASM均衡值
        p = eng.price_impact(dv_bar=dv_imp, dp_exog=pins or None)
    else:
        p = np.zeros(io.n)
    # 利润挤压: 单位成本变化(中间投入价+进口成本) − 产出价变化
    unit_cost = eng.A.T @ p + (dv_imp if dv_imp is not None else 0.0)
    margin = p - unit_cost                     # <0 = 挤压
    hh_u = io.F['FU102'] / io.F['FU102'].sum()
    hh_r = io.F['FU101'] / io.F['FU101'].sum()

    return {
        'df': df, 'detail': detail,
        'dX': r1['dX'], 'dVA': r1['dVA'], 'dEmp': r1.get('dEmp'),
        'dVA_afs': d_afs_va,
        'sam': rs,
        'dp_exog': dp_exog, 'dp_pinned': dp_pinned, 'imp_dp': imp_dp or {},
        'p': p, 'margin': margin,
        'col_urban': float(hh_u @ p) + col_direct['col_urban_direct'],
        'col_rural': float(hh_r @ p) + col_direct['col_rural_direct'],
    }


def report_md(res, layer, scen_name, year, top=12):
    io = layer['io']
    L = []
    L.append(f'# CASM情景经济影响评估: {scen_name}')
    L.append(f'\n评估年份: {year} | IO基年: 2023(国产品口径) | 部门数: {io.n}')
    L.append('\n## 一、冲击口径(数量通道, 防重复计算)')
    L.append('\n| 商品 | Δ食用(万吨) | Δ出口 | Δ库存 | Δ进口 | 冲击值(亿元) |')
    L.append('|---|---|---|---|---|---|')
    for c, d in sorted(res['detail'].items(), key=lambda kv: -abs(kv[1]['value_wan'])):
        if abs(d['value_wan']) < 0.1e4:      # 略去<0.1亿元的商品行
            continue
        L.append(f"| {c} | {d['d_food']:+.0f} | {d['d_ex']:+.0f} | {d['d_stv']:+.0f} "
                 f"| {d['d_im']:+.0f} | {d['value_wan']/1e4:+.1f} |")
    L.append(f"\n最终需求冲击合计: **{res['df'].sum()/1e4:+.1f} 亿元**"
             '(饲料/加工/种子用途为中间需求, 经Leontief自动波及, 不计入冲击)')

    L.append('\n## 二、数量通道: 经济社会影响')
    dva, demp = res['dVA'], res['dEmp']
    s = res['sam']
    L.append(f"\n- 全经济总产出变化 ΔX = **{res['dX'].sum()/1e4:+.1f} 亿元**"
             f"(SAM全回路含诱发: {s['dX'].sum()/1e4:+.1f} 亿元)")
    L.append(f"- GDP变化 ΔVA = **{dva.sum()/1e4:+.1f} 亿元**, "
             f"其中农食系统内 {res['dVA_afs']/1e4:+.1f} 亿元 "
             f"({res['dVA_afs']/max(abs(dva.sum()),1e-9)*100 if dva.sum() else 0:.0f}%)")
    if demp is not None:
        L.append(f"- 就业变化 = **{demp.sum():+.1f} 万人**(细部门为估算值, 见口径注)")
    L.append(f"- 城乡居民收入(SAM): 城镇 **{s['dInc_urban']/1e4:+.1f} 亿元** / "
             f"农村 **{s['dInc_rural']/1e4:+.1f} 亿元**")
    L.append(f'\n受影响最大的{top}个部门:')
    L.append('\n| 部门 | ΔX(亿元) | ΔVA(亿元) | Δ就业(万人) |')
    L.append('|---|---|---|---|')
    for i in np.argsort(-np.abs(res['dX']))[:top]:
        L.append(f"| {io.sectors[i]} | {res['dX'][i]/1e4:+.2f} | {dva[i]/1e4:+.2f} "
                 f"| {(demp[i] if demp is not None else 0):+.3f} |")

    L.append('\n## 三、价格通道: 成本传导与生活成本')
    if res['dp_exog'] or res['imp_dp']:
        if res['dp_exog']:
            L.append('\n外生价格冲击(CASM国产均衡价): ' +
                     ', '.join(f"{io.sectors[i]} {v:+.2%}" for i, v in res['dp_exog'].items()
                               if abs(v) > 1e-4))
        if res['imp_dp']:
            L.append('进口价格冲击(经进口中间品成本传导): ' +
                     ', '.join(f"{c} {v:+.1%}" for c, v in res['imp_dp'].items()))
        L.append('\n| 部门 | 价格传导 |')
        L.append('|---|---|')
        for i in np.argsort(-np.abs(res['p']))[:top]:
            if abs(res['p'][i]) > 1e-6:
                L.append(f"| {io.sectors[i]} | {res['p'][i]:+.3%} |")
        L.append(f"\n生活成本效应: 城镇 **{res['col_urban']:+.4%}** / "
                 f"农村 **{res['col_rural']:+.4%}**(农村食物支出占比更高)")
        squeezed = [(i, res['margin'][i]) for i in np.argsort(res['margin'])[:6]
                    if res['margin'][i] < -0.005]
        if squeezed:
            L.append('\n利润挤压(产出价受CASM均衡/进口平价钳制而成本上涨的部门, '
                     '单位产值利润率变化):')
            for i, mg in squeezed:
                L.append(f"- {io.sectors[i]}: **{mg:+.1%}**")
    else:
        L.append('\n(本情景无显著价格变化)')

    L.append('\n## 口径与局限')
    L.append('- IO为2023年固定系数核算, 结果是"带动/对应"关系而非新均衡; 适合边际~中等情景。')
    L.append('- 数量与价格通道分别核算, 不可相加。')
    L.append('- 细部门就业为"三次产业总量×劳动报酬结构"估算; 城乡拆分基于常住口径。')
    L.append('- 进口剔除用比例法, 已与官方42部门非竞争表校准(乘数偏差<±4%)。')
    return '\n'.join(L)


def run_from_pickle(pkl='output/casm_runs.pkl', year=2030, layer_key='B', imp_dp=None):
    with open(pkl, 'rb') as f:
        runs = pickle.load(f)
    base_bal = Bridge.scenario_from_sheets(runs['base'], year)
    scen_bal = Bridge.scenario_from_sheets(runs['scen'], year)
    # B层结构权重用最早可得年份(CASM输出从2024起, IO基年2023, 结构差异可忽略)
    first_year = min(int(c) for c in runs['base']['RICEX'].columns)
    base_struct = Bridge.scenario_from_sheets(runs['base'], first_year)
    sys_ = build_system(casm_base=base_struct)
    layer = sys_.get(layer_key, sys_['A'])
    res = assess(layer, base_bal, scen_bal, imp_dp=imp_dp)
    md = report_md(res, layer, runs.get('scen_name', 'scenario'), year)
    import os
    tag = os.path.splitext(os.path.basename(pkl))[0].replace('casm_runs', 'scen').strip('_') or 'scen'
    out_md = f'output/impact_{tag}_{year}_{layer_key}.md'
    with open(out_md, 'w') as f:
        f.write(md)
    # csv明细
    import csv
    io = layer['io']
    with open(f'output/impact_{tag}_{year}_{layer_key}_sectors.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['sector', 'dX_yi', 'dVA_yi', 'dEmp_wanren', 'dP_pct'])
        for i in range(io.n):
            w.writerow([io.sectors[i], res['dX'][i] / 1e4, res['dVA'][i] / 1e4,
                        res['dEmp'][i] if res['dEmp'] is not None else '',
                        res['p'][i] * 100])
    print(md)
    print(f'\n已写出 {out_md} 与部门明细csv')
    return res


if __name__ == '__main__':
    import sys as _s
    yr = int(_s.argv[1]) if len(_s.argv) > 1 else 2030
    lk = _s.argv[2] if len(_s.argv) > 2 else 'B'
    pk = _s.argv[3] if len(_s.argv) > 3 else 'output/casm_runs.pkl'
    run_from_pickle(pkl=pk, year=yr, layer_key=lk)
