# -*- coding: utf-8 -*-
"""sam — 社会核算矩阵(SAM): 生产×要素×机构 拼表 + SAM乘数。

账户结构 (n生产部门 + 9):
  0..n-1  生产部门(可用A层211或B层拆分表)
  LAB_U/LAB_R  劳动·城镇/农村(按部门城乡归属拆分, 保留"农业报酬归农村"的部门特异性)
  CAP     资本 (=折旧+营业盈余)
  HH_U    城镇居民   HH_R 农村居民
  ENT     企业       GOV  政府
  KAP     资本账户(储蓄-投资)    ROW  国外

流量来源: IO表(生产/要素/消费/税/进出口) + 城乡拆分(satellite) +
          居民可支配收入总量(年鉴2023) 。机构间转移无资金流量表 →
          用"净转移"残差列平衡并明示(企业留存→资本账户, 政府/企业→居民净转移)。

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

    # --- 机构收入校准: 居民可支配收入总量 → 净转移(ENT/GOV→HH)---
    y_u = POP_URBAN * INC_URBAN * 1e4
    y_r = POP_RURAL * INC_RURAL * 1e4
    # 毛收入>可支配 → 差额为直接税/社保净缴纳(居民→政府);
    # 毛收入<可支配 → 差额为净转移收入(企业/政府→居民, 对半近似)。无资金流量表, 明示近似。
    tax_u = max(S[iU, iLU] - y_u, 0.0)
    tax_r = max(S[iR, iLR] - y_r, 0.0)
    tr_u = max(y_u - S[iU, iLU], 0.0)
    tr_r = max(y_r - S[iR, iLR], 0.0)
    ent_inc = S[iE, iC]
    S[iG, iU], S[iG, iR] = tax_u, tax_r
    S[iU, iE], S[iU, iG] = tr_u / 2, tr_u / 2
    S[iR, iE], S[iR, iG] = tr_r / 2, tr_r / 2

    # --- 机构支出 ---
    S[:n, iU] = io.F['FU102']                            # 城镇消费
    S[:n, iR] = io.F['FU101']                            # 农村消费
    if io.F_imp:
        S[iW, iU] = io.F_imp.get('FU102', np.zeros(n)).sum()
        S[iW, iR] = io.F_imp.get('FU101', np.zeros(n)).sum()
    S[iK, iU] = y_u - S[:n, iU].sum() - S[iW, iU]        # 居民储蓄
    S[iK, iR] = y_r - S[:n, iR].sum() - S[iW, iR]
    S[:n, iG] = io.F['FU103']                            # 政府消费
    S[iK, iE] = ent_inc - S[iU, iE] - S[iR, iE]          # 企业留存→资本账户
    # 政府: 收入=生产税+居民直接税, 支出=消费+转移+储蓄(残差)
    gov_inc = S[iG, :n].sum() + S[iG, iU] + S[iG, iR]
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
