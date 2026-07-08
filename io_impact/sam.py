# -*- coding: utf-8 -*-
"""sam — 社会核算矩阵(SAM): 生产×要素×机构 拼表 + SAM乘数。

账户结构 (n生产部门 + 9):
  0..n-1  生产部门(可用A层211或B层拆分表)
  LAB_U/LAB_R  劳动·城镇/农村(按部门城乡归属拆分, 保留"农业报酬归农村"的部门特异性)
  CAP     资本 (=折旧+营业盈余)
  HH_U    城镇居民   HH_R 农村居民
  ENT     企业       GOV  政府
  KAP     资本账户(储蓄-投资)    ROW  国外

流量来源(v3): IO表(生产/要素/消费/税/进出口) + 城乡拆分(satellite) +
  资金流量表(非金融交易2022, 名义GDP缩放到2023; fof.py): 财产收入/所得税/
  社保缴款/社保福利/社会补助的机构间真实流量 +
  城乡收入来源构成(2023年鉴6-25/6-31): 财产/转移/税负的城乡分配权重。
  年鉴文件缺失时回退到可支配收入总量残差闭合。

SAM乘数: 内生{生产, LAB, CAP, HH_U, HH_R, ENT}, 外生{GOV, KAP, ROW},
  M = (I − S̃)^{-1}, S̃=内生块支出份额矩阵。Type II 的推广, 多了资本→企业→居民回路。
"""
import numpy as np
from satellite import urban_rural_shares, POP_URBAN, POP_RURAL, INC_URBAN, INC_RURAL

ACC = ['LAB_U', 'LAB_R', 'CAP', 'HH_U', 'HH_R', 'ENT', 'GOV', 'KAP', 'ROW']


def build_sam(io):
    """返回 (SAM矩阵(n+8,n+8), 账户名list)。单位万元。行=收入, 列=支出。"""
    n = io.n
    names = list(io.sectors) + ACC
    N = n + 9
    iLU, iLR, iC, iU, iR, iE, iG, iK, iW = range(n, N)
    S = np.zeros((N, N))

    # --- 生产块 ---
    S[:n, :n] = io.Z                                     # 中间投入
    ur, _ = urban_rural_shares(io)
    S[iLU, :n] = ur[0] * io.VA['VA001']                  # 劳动报酬(城镇居民部分)
    S[iLR, :n] = ur[1] * io.VA['VA001']                  # 劳动报酬(农村居民部分)
    S[iC, :n] = io.VA['VA003'] + io.VA['VA004']          # 资本(折旧+盈余)
    S[iG, :n] = io.VA['VA002']                           # 生产税净额(可为负)
    if io.Z_imp is not None:                             # 进口中间品→ROW
        S[iW, :n] += io.Z_imp.sum(0)

    # --- 要素→机构 ---
    S[iU, iLU] = S[iLU, :n].sum()
    S[iR, iLR] = S[iLR, :n].sum()
    S[iE, iC] = S[iC, :n].sum()                          # 资本收入全部先归企业

    # --- 机构块: 资金流量表(非金融交易2022, 缩放2023) + 城乡收入来源构成(2023) ---
    # 回退: 文件缺失时用可支配收入总量残差闭合(旧法)。
    ent_inc = S[iE, iC]
    try:
        from fof import load_fof, income_sources_2023
        fof = load_fof()
        inc = income_sources_2023()
        W = 1e4                                          # 亿元→万元
        pop_u, pop_r = POP_URBAN, POP_RURAL
        tot = lambda k, cw: {kk: inc[kk][k] * (pop_u if kk == 'urban' else pop_r)
                             for kk in ('urban', 'rural')}
        # 城乡分配权重(按收入来源总量)
        prop_t = {k: inc[k]['property'] * (pop_u if k == 'urban' else pop_r) for k in inc}
        trans_t = {k: inc[k]['transfer'] * (pop_u if k == 'urban' else pop_r) for k in inc}
        wage_t = {k: inc[k]['wage'] * (pop_u if k == 'urban' else pop_r) for k in inc}
        wsh = lambda d: d['urban'] / (d['urban'] + d['rural'])
        # 1) 财产收入: 企业→居民(利息+红利+其他, FOF住户来源)
        prop_hh = fof['财产收入']['HH'][1] * W
        S[iU, iE] += prop_hh * wsh(prop_t)
        S[iR, iE] += prop_hh * (1 - wsh(prop_t))
        # 2) 转移收入: 政府→居民(社保福利+社会补助+其他经常转移中归居民部分)
        tr_hh = (fof['社会保险福利']['HH'][1] + fof['社会补助']['HH'][1]) * W
        S[iU, iG] += tr_hh * wsh(trans_t)
        S[iR, iG] += tr_hh * (1 - wsh(trans_t))
        # 3) 居民直接税+社保缴款 → 政府(按工资性收入总量分城乡)
        tax_hh = (fof['所得税、财产税']['HH'][0] + fof['社会保险缴款']['HH'][0]) * W
        S[iG, iU] += tax_hh * wsh(wage_t)
        S[iG, iR] += tax_hh * (1 - wsh(wage_t))
        # 4) 企业直接税 → 政府(FOF所得税国内合计−住户部分)
        tax_ent = (fof['所得税、财产税']['GOV'][1] - fof['所得税、财产税']['HH'][0]) * W
        S[iG, iE] += max(tax_ent, 0.0)
        meta_src = 'fof2022_scaled'
    except Exception:
        y_u0 = POP_URBAN * INC_URBAN * 1e4
        y_r0 = POP_RURAL * INC_RURAL * 1e4
        S[iG, iU] = max(S[iU, iLU] - y_u0, 0.0)
        S[iG, iR] = max(S[iR, iLR] - y_r0, 0.0)
        S[iU, iE] = S[iU, iG] = max(y_u0 - S[iU, iLU], 0.0) / 2
        S[iR, iE] = S[iR, iG] = max(y_r0 - S[iR, iLR], 0.0) / 2
        meta_src = 'residual_fallback'

    # --- 机构支出 ---
    y_u = S[iU, :].sum() - S[iG, iU]                     # 城镇可支配=毛收入−直接税
    y_r = S[iR, :].sum() - S[iG, iR]
    S[:n, iU] = io.F['FU102']                            # 城镇消费
    S[:n, iR] = io.F['FU101']                            # 农村消费
    if io.F_imp:
        S[iW, iU] = io.F_imp.get('FU102', np.zeros(n)).sum()
        S[iW, iR] = io.F_imp.get('FU101', np.zeros(n)).sum()
    S[iK, iU] = y_u - S[:n, iU].sum() - S[iW, iU]        # 居民储蓄(残差)
    S[iK, iR] = y_r - S[:n, iR].sum() - S[iW, iR]
    S[:n, iG] = io.F['FU103']                            # 政府消费
    S[iK, iE] = ent_inc - S[iU, iE] - S[iR, iE] - S[iG, iE]  # 企业留存→资本账户
    gov_inc = S[iG, :].sum()
    gov_out = S[:n, iG].sum() + S[iU, iG] + S[iR, iG]
    S[iK, iG] = gov_inc - gov_out                        # 政府储蓄(可为负)

    # --- 资本账户: 投资 ---
    S[:n, iK] = io.F['FU201'] + io.F['FU202']
    if io.F_imp:
        S[iW, iK] = (io.F_imp.get('FU201', np.zeros(n)) +
                     io.F_imp.get('FU202', np.zeros(n))).sum()

    # --- ROW ---
    S[:n, iW] = io.F['EX']                               # 出口(国外买国货)
    row_inc = S[iW, :].sum()
    row_out = S[:n, iW].sum()
    S[iK, iW] = row_inc - row_out                        # 国外储蓄(经常账户逆差)

    return S, names


def check_sam(S, names, io):
    """行和=列和(账户平衡)。生产账户天然差=进口投入已在ROW行, 应精确。"""
    r, c = S.sum(1), S.sum(0)
    scale = max(S.max(), 1.0)
    gap = (r - c) / scale
    worst = np.argsort(-np.abs(gap))[:6]
    return [(names[i] if i < len(names) else i, r[i], c[i], gap[i]) for i in worst]


def sam_multiplier(S, n):
    """内生: 生产+LAB+CAP+HH_U+HH_R+ENT (前n+5个账户... 按ACC序取)。"""
    endo = list(range(n)) + [n + 0, n + 1, n + 2, n + 3, n + 4, n + 5]   # ..ENT
    Se = S[np.ix_(endo, endo)]
    tot = S.sum(0)[endo]                                 # 各内生账户总支出
    tot = np.where(tot > 0, tot, 1.0)
    Ashare = Se / tot[None, :]
    M = np.linalg.inv(np.eye(len(endo)) - Ashare)
    return M, endo


def sam_impact(S, io, df):
    """外生注入Δf(生产账户) → 全账户收入变化。返回城乡居民收入等。"""
    n = io.n
    M, endo = sam_multiplier(S, n)
    z = np.zeros(len(endo))
    z[:n] = df
    dy = M @ z
    return {'dX': dy[:n], 'dLAB': dy[n] + dy[n + 1], 'dCAP': dy[n + 2],
            'dInc_urban': dy[n + 3], 'dInc_rural': dy[n + 4], 'dENT': dy[n + 5]}


if __name__ == '__main__':
    from io_data import load_b01, domesticize
    io = domesticize(load_b01())
    S, names = build_sam(io)
    print('SAM账户平衡(最差6个, 相对差):')
    for nm, r, c, g in check_sam(S, names, io):
        print(f'  {nm}: 行和={r/1e8:.2f} 列和={c/1e8:.2f} 万亿, 差={g:+.2e}')
    n = io.n
    M, endo = sam_multiplier(S, n)
    for s in ('谷物', '其他农产品', '屠宰及肉类加工品'):
        i = io.sectors.index(s)
        # SAM产出乘数 vs TypeII对比
        print(f'  {s}: SAM产出乘数={M[:n, i].sum():.3f} '
              f'城乡收入乘数={M[n+3, i]:.3f}/{M[n+4, i]:.3f}')
    dfv = np.zeros(n)
    dfv[io.sectors.index('其他农产品')] = 790.4e4     # 大豆演示冲击790亿
    r = sam_impact(S, io, dfv)
    print(f'大豆790亿冲击(SAM全回路): ΔX={r["dX"].sum()/1e4:.0f}亿 '
          f'城镇收入+{r["dInc_urban"]/1e4:.0f}亿 农村收入+{r["dInc_rural"]/1e4:.0f}亿')
