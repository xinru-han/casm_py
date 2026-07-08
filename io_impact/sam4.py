# -*- coding: utf-8 -*-
"""sam4 — v4: IFPRI标准中国农食SAM(2023)。

账户(155): 60活动(a-) + 70商品(c-) + trc + 要素5(flab-l/m/h, flnd, fcap)
          + 住户10(hhd-u1..5, r1..5) + ent + gov
          + 税4(stax, mtax, atax, dtax) + s-i + dstk + row

记账惯例(IFPRI): 商品行按购买者价向所有使用方收款; 商品列支付:
  国内活动(基本价make) + 进口(row) + 产品税(stax, 已剔关税) + 关税(mtax) + margins(trc);
  trc列付给贸易/运输商品(b02 margins负项)。
活动列: 中间品(购买者价) + flab×3(教育三档,普查间接法) + flnd(农业, 成本收益地租份额)
  + fcap + atax(VA002生产税净额, 农业为负=补贴, 保留符号)。
要素→机构: 劳动按活动城乡构成(普查)+λ工资校准分城乡, 组内按五等份收入分位;
  地租→农村81%/城镇19%; 资本→ent。
机构: FOF财产收入/转移/直接税(税务年鉴分行业PIT/CIT), 储蓄为残差→s-i(自动平衡)。
"""
import numpy as np
from sut import SUT
from taxes import taxes_by_activity, tariff_by_product
from factors import skill_by_class, land_share_agriculture
from hh_quintile import households
from census_emp import rural_share_by_class
from fof import load_fof, income_sources_2023

# 60活动 → GB两位码前缀
ACT_PREFIX = [
    ['01'], ['02'], ['03'], ['04'], ['05'], ['06'], ['07'], ['08', '09'],
    ['10', '11', '12'], ['13'], ['14'], ['15', '16'], ['17', '18', '19'],
    ['20', '21'], ['22', '23', '24'], ['25'], ['26'], ['27'], ['28', '29'],
    ['30'], ['31'], ['32'], ['33'], ['34'], ['35'], ['36'], ['37'], ['38'],
    ['39'], ['40'], ['41', '42', '43'], ['44'], ['45', '46'], ['47'], ['48'],
    ['49'], ['50'], ['51'], ['52'], ['53'], ['54'], ['55'], ['56'],
    ['57', '58', '59'], ['60'], ['61', '62'], ['63', '64', '65'], ['66', '69'],
    ['67'], ['68'], ['70'], ['71', '72'], ['73'], ['74', '75'],
    ['76', '77', '78', '79'], ['80', '81', '82'], ['83'], ['84', '85'],
    ['86', '87', '88', '89', '90'], ['91', '92', '93', '94', '95', '96'],
]
FOOD_KEYS = ('农产品', '畜牧', '渔产品', '食品', '烟草', '住宿和餐饮')
POP_U, POP_R = 93267.0, 47700.0
WAGE_SH = {'urban': 0.604, 'rural': 0.422}   # 收入来源构成(fof)会覆盖


def build_sam4():
    t = SUT()
    nA, nC = len(t.activities), len(t.products)
    hh = households()
    nH = len(hh)
    ACC = ([f'a-{s}' for s in t.activities] + [f'c-{s}' for s in t.products] +
           ['trc', 'flab-l', 'flab-m', 'flab-h', 'flnd', 'fcap'] +
           [h['name'] for h in hh] + ['ent', 'gov', 'stax', 'mtax', 'atax', 'dtax',
                                      's-i', 'dstk', 'row'])
    idx = {name: i for i, name in enumerate(ACC)}
    N = len(ACC)
    S = np.zeros((N, N))
    iA = np.arange(nA)
    iC = nA + np.arange(nC)
    iT = idx['trc']
    iFL = [idx['flab-l'], idx['flab-m'], idx['flab-h']]
    iLND, iCAP = idx['flnd'], idx['fcap']
    iH = [idx[h['name']] for h in hh]
    iE, iG = idx['ent'], idx['gov']
    iSX, iMX, iAX, iDX = idx['stax'], idx['mtax'], idx['atax'], idx['dtax']
    iSI, iDS, iW = idx['s-i'], idx['dstk'], idx['row']

    # ============ 生产与商品块 ============
    S[np.ix_(iC, iA)] = t.U_pur                     # 商品→活动(中间使用, 购买者价)
    S[np.ix_(iA, iC)] = t.V.T                       # 活动←商品(国内供给, 基本价)
    tariff = tariff_by_product(t.products, t.IM)
    S[iW, iC] = t.IM                                # 进口
    S[iMX, iC] = tariff
    S[iSX, iC] = t.TP - tariff                      # 产品税(剔关税)
    S[np.ix_([iT], iC)] = np.maximum(t.MG, 0.0)[None, :]      # margins→trc
    neg = np.where(t.MG < 0, -t.MG, 0.0)
    S[np.ix_(iC, [iT])] = neg[:, None]              # trc→贸易运输商品

    # ============ 活动列: 要素与生产税 ============
    sk = skill_by_class()
    rs = rural_share_by_class()
    lab = t.VA['VA001'].copy()
    cap = t.VA['VA003'] + t.VA['VA004']
    # 农地: 从农业(活动0)的劳动+资本中拆出
    s_land = land_share_agriculture()
    land_a = np.zeros(nA)
    land_a[0] = min(s_land * t.VA['TI'][0], 0.9 * (lab[0] + cap[0]))
    shrink = 1 - land_a[0] / (lab[0] + cap[0])
    lab[0] *= shrink
    cap[0] *= shrink
    # 技能份额与城乡份额(按活动前缀就业加权)
    from census_emp import employment_2023_by_class
    emp_cls = employment_2023_by_class()
    skill_a = np.zeros((3, nA))
    rural_a = np.zeros(nA)
    for a, prefs in enumerate(ACT_PREFIX):
        w = np.array([emp_cls.get(p, 0.0) for p in prefs])
        if w.sum() <= 0:
            w = np.ones(len(prefs))
        w = w / w.sum()
        for ti, tier in enumerate(('low', 'medium', 'high')):
            skill_a[ti, a] = sum(w[k] * sk.get(p, {}).get(tier, 1 / 3)
                                 for k, p in enumerate(prefs))
        rural_a[a] = sum(w[k] * rs.get(p, 0.3) for k, p in enumerate(prefs))
    skill_a /= skill_a.sum(0, keepdims=True)
    for ti in range(3):
        S[iFL[ti], iA] = skill_a[ti] * lab
    S[iLND, iA] = land_a
    S[iCAP, iA] = cap
    S[iAX, iA] = t.VA['VA002']                      # 生产税净额(农业为负=补贴)

    # ============ 要素→机构 ============
    # 劳动城乡: 农业按常住(rural_a[0]≈0.81), 非农λ校准到农村工资性收入总量
    inc_src = income_sources_2023()
    rural_wage_target = inc_src['rural']['wage'] * POP_R          # 万元? 元/人×万人=万元
    lo, hi = 0.05, 1.5
    nonag = np.arange(1, nA)
    for _ in range(60):
        lam = (lo + hi) / 2
        sh = rural_a * lam / (1 - rural_a + rural_a * lam)
        tot = (lab[nonag] * sh[nonag]).sum()
        lo, hi = (lam, hi) if tot < rural_wage_target else (lo, lam)
    rsh = rural_a * lam / (1 - rural_a + rural_a * lam)
    rsh[0] = rural_a[0]
    # 每档劳动的城乡收入
    lab_ur = {'urban': (skill_a * (lab * (1 - rsh))).sum(1),
              'rural': (skill_a * (lab * rsh)).sum(1)}            # (3,)每档
    # 组内按五等份"工资性收入"份额(∝收入×来源构成中的工资份额, 同组内同构成)
    def qshare(group, key='wage', power=1.0):
        rec = [h for h in hh if h['name'][4] == ('u' if group == 'urban' else 'r')]
        w = np.array([h['income'] ** power for h in rec])
        return w / w.sum()
    for ti in range(3):
        for g, hs in (('urban', iH[:5]), ('rural', iH[5:])):
            S[hs, iFL[ti]] += lab_ur[g][ti] * qshare(g)
    # 地租: 农村81%/城镇19%(普查农业常住), 组内∝经营净收入(≈收入)
    S[iH[5:], iLND] += land_a.sum() * rural_a[0] * qshare('rural')
    S[iH[:5], iLND] += land_a.sum() * (1 - rural_a[0]) * qshare('urban')
    S[iE, iCAP] = cap.sum()

    # ============ 机构转移(FOF) 与税(税务年鉴) ============
    fof = load_fof()
    W = 1e4
    prop_hh = fof['财产收入']['HH'][1] * W
    pt = {k: inc_src[k]['property'] * (POP_U if k == 'urban' else POP_R) for k in inc_src}
    pu = pt['urban'] / (pt['urban'] + pt['rural'])
    S[iH[:5], iE] += prop_hh * pu * qshare('urban', power=1.5)     # 财产收入偏高收入组
    S[iH[5:], iE] += prop_hh * (1 - pu) * qshare('rural', power=1.5)
    tr_hh = (fof['社会保险福利']['HH'][1] + fof['社会补助']['HH'][1]) * W
    tt = {k: inc_src[k]['transfer'] * (POP_U if k == 'urban' else POP_R) for k in inc_src}
    tu = tt['urban'] / (tt['urban'] + tt['rural'])
    S[iH[:5], iG] += tr_hh * tu / 5                                # 组内人均等额
    S[iH[5:], iG] += tr_hh * (1 - tu) / 5
    # 直接税: PIT(∝收入^2累进) + 社保缴款(∝工资收入) → dtax/gov
    tax_act, _ = taxes_by_activity(t.activities, t)
    pit, cit = tax_act['pit'].sum(), tax_act['cit'].sum()
    contrib = fof['社会保险缴款']['HH'][0] * W
    wage_tot = {k: inc_src[k]['wage'] * (POP_U if k == 'urban' else POP_R) for k in inc_src}
    wu = wage_tot['urban'] / (wage_tot['urban'] + wage_tot['rural'])
    S[iDX, iH[:5]] += pit * wu * qshare('urban', power=2.0)
    S[iDX, iH[5:]] += pit * (1 - wu) * qshare('rural', power=2.0)
    S[iG, iH[:5]] += contrib * wu * qshare('urban')
    S[iG, iH[5:]] += contrib * (1 - wu) * qshare('rural')
    S[iDX, iE] = cit
    S[iG, iDX] = S[iDX, :].sum()
    S[iG, iSX] = S[iSX, :].sum()
    S[iG, iMX] = S[iMX, :].sum()
    S[iG, iAX] = S[iAX, :].sum()

    # ============ 住户消费(五等份Engel×食品/非食品桥) ============
    food = np.array([any(k in p for k in FOOD_KEYS) for p in t.products])
    base_mix = {'urban': t.F_pur['FU102'], 'rural': t.F_pur['FU101']}
    for g, hs, rows_g in (('urban', hh[:5], iH[:5]), ('rural', hh[5:], iH[5:])):
        mix = base_mix[g]
        f_avg = mix[food].sum() / mix.sum()
        cons_tot = mix.sum()                       # 定标到SUT居民消费
        cshare = np.array([h['cons'] * h['pop'] for h in hs])
        cshare = cshare / cshare.sum()
        fs = np.array([h['shares'][0] for h in hs])
        fs = fs * f_avg / (cshare @ fs)            # 重定标: 保持城乡食品合计
        fs = np.clip(fs, 0.01, 0.99)
        for k in range(5):
            col = np.where(food, mix * fs[k] / f_avg,
                           mix * (1 - fs[k]) / (1 - f_avg)) * cshare[k]
            S[iC, rows_g[k]] = col

    # ============ 政府/投资/库存/国外 ============
    S[iC, iG] = t.F_pur['FU103']
    S[iC, iSI] = t.F_pur['FU201']
    S[iC, iDS] = t.F_pur['FU202']
    S[iDS, iSI] = t.F_pur['FU202'].sum()
    S[iC, iW] = t.F_pur['EX']

    # ============ 残差闭合(储蓄) → 全矩阵自动平衡 ============
    for k in range(nH):
        S[iSI, iH[k]] = S[iH[k], :].sum() - S[:, iH[k]].sum() + S[iSI, iH[k]]
    S[iSI, iE] = S[iE, :].sum() - S[:, iE].sum() + S[iSI, iE]
    S[iSI, iG] = S[iG, :].sum() - S[:, iG].sum() + S[iSI, iG]
    S[iSI, iW] = S[iW, :].sum() - S[:, iW].sum() + S[iSI, iW]
    return S, ACC, t, hh


def check(S, ACC):
    r, c = S.sum(1), S.sum(0)
    scale = S.max()
    gap = np.abs(r - c) / scale
    worst = np.argsort(-gap)[:8]
    return [(ACC[i], r[i] / 1e8, c[i] / 1e8, gap[i]) for i in worst]


if __name__ == '__main__':
    S, ACC, t, hh = build_sam4()
    print(f'SAM v4: {len(ACC)}账户, 矩阵和={S.sum()/1e8:.1f}万亿')
    print('账户平衡(最差8):')
    for nm, r, c, g in check(S, ACC):
        print(f'  {nm}: 行={r:.2f} 列={c:.2f} 万亿 差={g:.2e}')
    # 关键结构量
    iH0 = ACC.index('hhd-r1')
    sav = [S[ACC.index('s-i'), ACC.index(h["name"])] / 1e4 for h in hh]
    print('住户储蓄(亿):', [f'{v:.0f}' for v in sav])
    print(f"农地要素总量: {S[ACC.index('flnd'), :].sum()/1e8:.2f}万亿")
    for tx in ('stax', 'mtax', 'atax', 'dtax'):
        print(f"  {tx}: {S[ACC.index(tx), :].sum()/1e8:.2f}万亿")


def sam4_multiplier(S, ACC, nA=60, nC=70):
    """内生: 活动+商品+trc+要素+住户+ent; 外生: gov/税转政府/s-i/dstk/row。"""
    endo = list(range(nA + nC + 1 + 5)) + [ACC.index(h) for h in ACC
                                           if h.startswith('hhd')] + [ACC.index('ent')]
    Se = S[np.ix_(endo, endo)]
    tot = S.sum(0)[endo]
    tot = np.where(tot > 0, tot, 1.0)
    M = np.linalg.inv(np.eye(len(endo)) - Se / tot[None, :])
    return M, endo


def export_csv(S, ACC, path='output/CHN_AFS_SAM_2023.csv'):
    import csv
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['SAM_CHN_2023(万元)'] + ACC + ['total'])
        for i, nm in enumerate(ACC):
            w.writerow([nm] + list(S[i]) + [S[i].sum()])
        w.writerow(['total'] + list(S.sum(0)) + [S.sum()])
    return path
