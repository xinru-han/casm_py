# -*- coding: utf-8 -*-
"""sam4_agsplit — SAM v4 农业品种拆分: a-农业→12子活动, c-农产品→12子商品。

子部门(与B层SPLIT_SPEC一致): 稻谷/小麦/玉米/其他谷物/大豆/油料/棉花/糖料/薯类/蔬菜/水果/其他种植
权重: CASM基年产量×价格(产值), 进口列按品种进口值, 残差"其他种植"吃父差额。
列拆分: 投入行∝产值份额, 化学产品行按品种化肥+农药强度(costdata)重排,
        flnd按品种地租份额; c列的进口/关税按品种进口值, 其余∝供给份额。
行拆分: 定向(饲料→a-畜牧业, 加工→a-农副食品加工/食品制造, 食用→10住户列,
        出口→row列) 与产值份额按λ=0.85混合作初值, RAS到行列双目标。
拆分后全SAM仍平衡(1e-9)。
"""
import numpy as np

SUBS = ['稻谷', '小麦', '玉米', '其他谷物', '大豆', '油料', '棉花', '糖料',
        '薯类', '蔬菜', '水果', '其他种植产品']
SUB_COMS = {'稻谷': ['RICE'], '小麦': ['WHEA'], '玉米': ['MAIZ'],
            '其他谷物': ['BARL', 'SORG', 'OTGR'], '大豆': ['SOYS'],
            '油料': ['RAPS', 'GRDS'], '棉花': ['COTT'], '糖料': ['SUGC', 'SUGB'],
            '薯类': ['POTA'], '蔬菜': ['VEGT'], '水果': ['FRTO'], '其他种植产品': []}
Q2V = 1000.0


def _vals(base, coms, keys=('QX', 'QDF', 'QDL', 'QDP', 'QDC', 'QE', 'QM')):
    out = {k: 0.0 for k in keys}
    for c in coms:
        if c not in base:
            continue
        p = base[c].get('P', 0.0)
        for k in keys:
            out[k] += base[c].get(k, 0.0) * p * Q2V
    return out


def split_sam4(S, ACC, t, casm_base, cost_shares=None, land_int=None, lam=0.85):
    """返回 (S2, ACC2)。casm_base: {commodity: {...}}(万元换算前原始万吨/元kg)。"""
    n = len(ACC)
    pa, pc = ACC.index('a-农业'), ACC.index('c-农产品')
    K = len(SUBS)
    V = {s: _vals(casm_base, SUB_COMS[s]) for s in SUBS}

    # ---- 产值/进口/用途份额 ----
    named_qx = sum(V[s]['QX'] for s in SUBS)
    a_tot = S[pa, :].sum()                       # a-农业总产出(基本价)
    w = np.array([V[s]['QX'] for s in SUBS])
    w[-1] = max(a_tot - named_qx, 0.02 * a_tot)  # 残差
    w = w / w.sum()
    im = np.array([V[s]['QM'] for s in SUBS])
    im_w = im / im.sum() if im.sum() > 0 else w
    use_w = {k: np.array([V[s][k] for s in SUBS]) for k in ('QDF', 'QDL', 'QDP', 'QDC', 'QE')}
    proc_w = use_w['QDP'] + use_w['QDC']

    def mix(dw, base_w=w):
        return (lam * dw / dw.sum() + (1 - lam) * base_w) if dw.sum() > 0 else base_w

    # ---- 新账户表 ----
    ACC2 = ([f'a-{s}' for s in SUBS] + [a for a in ACC if a != 'a-农业' and a != 'c-农产品'])
    # 保持顺序: 替换原位置
    ACC2 = []
    for x in ACC:
        if x == 'a-农业':
            ACC2 += [f'a-{s}' for s in SUBS]
        elif x == 'c-农产品':
            ACC2 += [f'c-{s}' for s in SUBS]
        else:
            ACC2.append(x)
    n2 = len(ACC2)
    old2new = {}
    j2 = 0
    A_rows, C_rows = [], []
    for i, x in enumerate(ACC):
        if x == 'a-农业':
            A_rows = list(range(j2, j2 + K)); j2 += K
        elif x == 'c-农产品':
            C_rows = list(range(j2, j2 + K)); j2 += K
        else:
            old2new[i] = j2; j2 += 1

    S2 = np.zeros((n2, n2))
    others = [i for i in range(n) if i not in (pa, pc)]
    for i in others:
        for j in others:
            S2[old2new[i], old2new[j]] = S[i, j]

    # ---- a-农业列(投入) 拆分 ----
    iChem = old2new[ACC.index('c-化学原料和化学制品')] if 'c-化学原料和化学制品' in ACC else None
    col_a = S[:, pa]
    Wcol = np.tile(w, (n, 1))                     # (n,K) 各行的分摊
    if cost_shares:
        inten = np.array([cost_shares.get(s, {}).get('化肥费', np.nan) +
                          cost_shares.get(s, {}).get('农药费', np.nan) for s in SUBS])
        kn = ~np.isnan(inten)
        if kn.any():
            inten[~kn] = (inten[kn] * w[kn]).sum() / w[kn].sum()
            wc = inten * w
            Wcol[ACC.index('c-化学原料和化学制品')] = wc / wc.sum()
    if land_int is not None:                      # flnd 行按品种地租强度
        li = np.array([land_int.get(s, np.nan) for s in SUBS])
        kn = ~np.isnan(li)
        li[~kn] = (li[kn] * w[kn]).sum() / w[kn].sum()
        wl = li * w
        Wcol[ACC.index('flnd')] = wl / wl.sum()
    for i in others:
        S2[old2new[i], A_rows] = col_a[i] * Wcol[i]
    # c-农产品→a-农业 (种子/自用): 对角×产值份额
    S2[np.ix_(C_rows, A_rows)] = np.diag(S[pc, pa] * w)

    # ---- a-农业行(销售=make) 拆分: 主要卖c-农产品(对角), 其余产品∝w ----
    S2[np.ix_(A_rows, C_rows)] = np.diag(S[pa, pc] * w)
    for j in others:
        S2[A_rows, old2new[j]] = S[pa, j] * w

    # ---- c-农产品列(供给方) 拆分 ----
    col_c = S[:, pc]
    sup_w = None
    for i in others:
        x = ACC[i]
        if x == 'row':
            alloc = im_w                          # 进口按品种进口值
        elif x == 'mtax':
            alloc = im_w
        else:
            alloc = w
        S2[old2new[i], C_rows] = col_c[i] * alloc
    # 子商品供给总量(列和) = 行RAS目标
    T = S2[:, C_rows].sum(0) + S2[np.ix_(A_rows, C_rows)].sum(0) \
        + S2[np.ix_(C_rows, C_rows)].sum(0)
    T = np.array([S2[:, C_rows[k]].sum() for k in range(K)])

    # ---- c-农产品行(使用方) 定向+RAS ----
    row_c = S[pc, :]
    B = np.zeros((K, n))                          # 初值(旧列索引)
    dir_map = {}
    for j, x in enumerate(ACC):
        if x == 'a-畜牧业':
            dir_map[j] = mix(use_w['QDL'])
        elif x in ('a-农副食品加工业', 'a-食品制造业'):
            dir_map[j] = mix(proc_w)
        elif x.startswith('hhd-'):
            dir_map[j] = mix(use_w['QDF'])
        elif x == 'row':
            dir_map[j] = mix(use_w['QE'])
    for j in range(n):
        if j in (pa, pc):
            continue
        B[:, j] = row_c[j] * dir_map.get(j, w)
    # RAS: 列和固定=row_c, 行和=T−(已定块: c→a子(种子)+c→c)
    seed = S[pc, pa] * w                          # 已放入C→A对角
    Tr = T - seed
    colv = row_c.copy(); colv[pa] = 0; colv[pc] = 0
    for _ in range(800):
        rs = B.sum(1)
        B *= np.where(rs > 0, Tr / np.where(rs > 0, rs, 1), 1.0)[:, None]
        cs = B.sum(0)
        B *= np.where(cs > 0, colv / np.where(cs > 0, cs, 1), 1.0)[None, :]
        if np.abs(B.sum(1) - Tr).max() <= 1e-9 * max(Tr.sum(), 1.0):
            break
    for j in range(n):
        if j in (pa, pc):
            continue
        S2[C_rows, old2new[j]] = B[:, j]

    # ---- 终平衡: a-子列的成本重排差额由fcap(资本盈余)吸收(兄弟守恒) ----
    iCap = old2new[ACC.index('fcap')]
    delta = S2[A_rows, :].sum(1) - S2[:, A_rows].sum(0)
    S2[iCap, A_rows] += delta
    # c-子行RAS后的微小残差由存货(dstk列)吸收
    iDS = old2new[ACC.index('dstk')]
    delta_c = S2[:, C_rows].sum(0) - S2[C_rows, :].sum(1)
    S2[C_rows, iDS] += delta_c
    S2[ACC2.index('dstk'), ACC2.index('s-i')] += delta_c.sum()
    return S2, ACC2


def land_intensity():
    """品种地租强度(占成本), 来自成本收益面板。"""
    import glob
    import pandas as pd
    from costdata import CROP_TO_SUB, PANEL_DIR
    out, wgt = {}, {}
    for f in glob.glob(f'{PANEL_DIR}/panel_*.csv'):
        df = pd.read_csv(f)
        crop = df['crop'].iloc[0]
        sub = CROP_TO_SUB.get(crop)
        if sub is None:
            continue
        d = df[df.year == 2023]
        if not len(d):
            d = df[df.year == df.year.max()]
        land = (d['cost_land'].fillna(0) + d['land_rent'].fillna(0)).mean()
        tot = d['C_var'].mean() + land
        out[sub] = out.get(sub, 0.0) + land / tot
        wgt[sub] = wgt.get(sub, 0) + 1
    return {s: out[s] / wgt[s] for s in out}


if __name__ == '__main__':
    import pickle
    from sam4 import build_sam4
    from bridge import Bridge
    from costdata import build_cost_shares
    S, ACC, t, hh = build_sam4()
    runs = pickle.load(open('output/casm_runs.pkl', 'rb'))
    fy = min(int(c) for c in runs['base']['RICEX'].columns)
    base = Bridge.scenario_from_sheets(runs['base'], fy)
    S2, ACC2 = split_sam4(S, ACC, t, base, cost_shares=build_cost_shares(),
                          land_int=land_intensity())
    r, c = S2.sum(1), S2.sum(0)
    gap = np.abs(r - c) / S2.max()
    worst = np.argsort(-gap)[:5]
    print(f'拆分后SAM: {len(ACC2)}账户')
    for i in worst:
        print(f'  {ACC2[i]}: 行={r[i]/1e8:.3f} 列={c[i]/1e8:.3f}万亿 差={gap[i]:.2e}')
    for s in ('稻谷', '玉米', '大豆', '蔬菜'):
        k = ACC2.index(f'c-{s}')
        print(f'  c-{s}: 供给={c[k]/1e8:.3f}万亿 (进口占'
              f'{S2[ACC2.index("row"), k]/max(c[k],1):.0%})')
