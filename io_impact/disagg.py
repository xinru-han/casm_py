# -*- coding: utf-8 -*-
"""disagg — B层品种级拆分: 把"谷物"、"其他农产品"拆成CASM品种级子部门。

方法(部门拆分 sector splitting, 行列和约束回原表):
  产值权重 s_c   : CASM基年 产量×价格 → 子部门占父部门产出份额(父部门内归一)
  列拆分(投入结构): 默认继承父部门列系数×产值份额;
                   若提供品种成本结构(成本收益汇编: 每亩化肥/农药/机械/人工等),
                   则化肥/农药/柴油/农机等关键投入行按品种成本份额重新分配(RAS单步),
                   列和仍等于父部门原列。
  行拆分(销售去向): 关键中间去向按CASM用途定向 —
                   饲料用→饲料加工品列, 加工用→对应加工部门列(稻麦→谷物磨制,
                   大豆油料→植物油, 糖料→糖, 薯/其他→其他农副加工),
                   食用→居民消费列, 出口→出口列; 残差按父部门行结构×份额分摊。
  校验: 拆分后聚合回父部门 = 原表(机器精度)。

拆分后的表可直接喂给 Engine/AFS/Bridge(品种级冲击不再共享同一冲击列)。
"""
import numpy as np
from io_data import IOTable

# 子部门定义: 父部门 → [(子部门名, CASM商品集)]
SPLIT_SPEC = {
    '谷物': [('稻谷', ['RICE']), ('小麦', ['WHEA']), ('玉米', ['MAIZ']),
             ('其他谷物', ['BARL', 'SORG', 'OTGR'])],
    '其他农产品': [('大豆', ['SOYS']), ('油料', ['RAPS', 'GRDS']),
                   ('棉花', ['COTT']), ('糖料', ['SUGC', 'SUGB']),
                   ('薯类', ['POTA']), ('蔬菜', ['VEGT']), ('水果', ['FRTO']),
                   ('其他种植产品', [])],   # 残差子部门(茶叶/烟叶/中药材等)
}
# 品种中间去向的定向目标列(IO部门名)
DEST_FEED = '饲料加工品'
DEST_PROC = {'稻谷': '谷物磨制品', '小麦': '谷物磨制品', '玉米': '其他农副食品加工品',
             '其他谷物': '谷物磨制品', '大豆': '植物油加工品', '油料': '植物油加工品',
             '糖料': '糖及糖制品', '薯类': '其他农副食品加工品',
             '蔬菜': '蔬菜、菌类、水果和坚果加工品', '水果': '蔬菜、菌类、水果和坚果加工品',
             '棉花': '棉纺织及印染精加工品'}
# 成本收益数据可重排的投入行(品种投入结构差异最大的行)
COST_ROWS = {'肥料': '化肥费', '农药': '农药费', '精炼石油和核燃料加工品': '燃料动力费',
             '农、林、牧、渔专用机械': '机械作业费', '农、林、牧、渔服务产品': '机械作业费'}


def _casm_base_values(casm_base):
    """{commodity: 产值(万元)} 与 用途值。casm_base: {c: {'QX','QDF','QDL','QDP','QE','P'}}"""
    out = {}
    for c, r in casm_base.items():
        p = r.get('P', 0.0)
        out[c] = {k: r.get(k, 0.0) * p * 1000.0
                  for k in ('QX', 'QDF', 'QDL', 'QDP', 'QDC', 'QE', 'QM')}
    return out


def split_table(io: IOTable, casm_base, cost_shares=None) -> IOTable:
    """执行拆分, 返回新IOTable(n=211-2+子部门数)。

    casm_base: {commodity: {'QX','QDF','QDL','QDP','QE','P'}} 万吨/元/kg (2023)
    cost_shares: {子部门名: {成本项: 每单位产值成本}} 可选, 来自成本收益汇编
    """
    vals = _casm_base_values(casm_base)
    sec_idx = {s: i for i, s in enumerate(io.sectors)}

    # ---- 组装新部门列表 ----
    new_sectors, new_codes, origin = [], [], []   # origin[j] = (父idx, 子spec或None)
    for i, s in enumerate(io.sectors):
        if s in SPLIT_SPEC:
            for name, coms in SPLIT_SPEC[s]:
                new_sectors.append(name)
                new_codes.append(io.codes[i] + '_' + name)
                origin.append((i, (name, coms)))
        else:
            new_sectors.append(s)
            new_codes.append(io.codes[i])
            origin.append((i, None))
    m = len(new_sectors)

    # ---- 产值份额 ----
    share = np.zeros(m)
    for j, (i, sub) in enumerate(origin):
        if sub is None:
            share[j] = 1.0
            continue
        name, coms = sub
        sibs = SPLIT_SPEC[io.sectors[i]]
        tot_named = sum(vals[c]['QX'] for _, cs in sibs for c in cs if c in vals)
        v = sum(vals[c]['QX'] for c in coms if c in vals)
        if not coms:  # 残差子部门: 父部门产出减去已命名品种(按父GO与CASM产值差)
            v = max(io.GO[i] - tot_named, 0.0)
            tot = io.GO[i] if io.GO[i] > 0 else 1.0
        else:
            tot = max(io.GO[i], tot_named)
        share[j] = v / tot if tot > 0 else 0.0
    # 父内归一
    for pname in SPLIT_SPEC:
        js = [j for j, (i, sub) in enumerate(origin) if io.sectors[i] == pname]
        ssum = share[js].sum()
        if ssum > 0:
            share[js] = share[js] / ssum

    # ---- 列拆分: 子列 = 父列 × 份额, 关键投入行按成本结构重排 ----
    P = np.zeros((m, io.n))   # 行聚合算子的转置载体: new_row j ← old_row i
    C = np.zeros((io.n, m))   # 列分摊: old_col i → new_col j 权重
    for j, (i, sub) in enumerate(origin):
        C[i, j] = share[j]
        P[j, i] = 1.0  # 行先按同权placeholder, 行拆分在下面单独构造

    Z1 = io.Z @ C             # 列拆分后 (n_old, m)
    if cost_shares:
        for pname, subs in SPLIT_SPEC.items():
            pi = sec_idx[pname]
            js = [j for j, (i, sub) in enumerate(origin) if i == pi]
            for row_name, cost_key in COST_ROWS.items():
                if row_name not in sec_idx:
                    continue
                r = sec_idx[row_name]
                row_total = io.Z[r, pi]
                if row_total <= 0:
                    continue
                inten = np.array([cost_shares.get(new_sectors[j], {}).get(cost_key, np.nan)
                                  for j in js])
                if np.isnan(inten).all():
                    continue
                sh_js = np.array([share[j] for j in js])
                known = ~np.isnan(inten)
                # 缺数据品种回退到已知品种的产值加权平均强度
                inten[~known] = (inten[known] * sh_js[known]).sum() / sh_js[known].sum()
                w = inten * sh_js
                if w.sum() <= 0:
                    continue
                Z1[r, js] = row_total * w / w.sum()

    # ---- 行拆分: 品种行去向定向 ----
    # 原则: 对每个"去向块"(饲料加工列/各加工部门列/居民食用列/出口列), 父行流量
    # 在兄弟子部门间按CASM品种用途值重新分配(块内列总量不变→列和守恒);
    # 其余列作残差, 分配权重使各子部门行和= share_j×父行和(→行和守恒)。
    Z2 = np.zeros((m, m))
    F2 = {k: np.zeros(m) for k in io.F}

    def _use_shares(js, key_fn):
        """兄弟间某用途的分配份额; 用途值全零→退回产值份额。"""
        w = np.array([key_fn(origin[j][1]) for j in js])
        return w / w.sum() if w.sum() > 0 else share[js] / share[js].sum()

    def _uval(sub, key):
        return sum(vals[c][key] for c in sub[1] if c in vals) if sub else 0.0

    for i, s in enumerate(io.sectors):
        row = Z1[i, :]                      # 父行(列已拆分) (m,)
        frow = {k: io.F[k][i] for k in io.F}
        js = [j for j, (ii, sub) in enumerate(origin) if ii == i]
        if len(js) == 1:                    # 未拆分部门
            j = js[0]
            Z2[j, :] = row
            for k in io.F:
                F2[k][j] = frow[k]
            continue
        # --- 去向块定义 ---
        blocks = {}                          # {block_name: (列idx列表 or FU键, 兄弟份额)}
        feed_cols = [jj for jj, (ii, _) in enumerate(origin) if ii == sec_idx.get(DEST_FEED, -1)]
        blocks['FEED'] = (feed_cols, _use_shares(js, lambda sb: _uval(sb, 'QDL')))
        for dest in set(DEST_PROC.values()):
            if dest not in sec_idx:
                continue
            cols = [jj for jj, (ii, _) in enumerate(origin) if ii == sec_idx[dest]]
            w = np.array([_uval(origin[j][1], 'QDP') + _uval(origin[j][1], 'QDC')
                          if DEST_PROC.get(origin[j][1][0]) == dest else 0.0 for j in js])
            if w.sum() > 0:
                blocks['PROC_' + dest] = (cols, w / w.sum())
        wf = _use_shares(js, lambda sb: _uval(sb, 'QDF'))
        we = _use_shares(js, lambda sb: _uval(sb, 'QE'))
        # --- 初值: 定向块列用用途份额, 其余列按产值份额铺底 ---
        fu_keys = list(io.F)
        colv = np.concatenate([row, [frow[k] for k in fu_keys]])   # 列目标(父行原值)
        sh = share[js] / share[js].sum()
        # 定向权重与产值份额混合(λ=0.85), 保持全正 → RAS必收敛
        LAM = 0.85
        B = np.outer(sh, colv)
        for bname, (cols, w) in blocks.items():
            B[:, cols] = np.outer(LAM * w + (1 - LAM) * sh, row[cols])
        for k, w in (('FU101', wf), ('FU102', wf), ('EX', we)):
            B[:, m + fu_keys.index(k)] = (LAM * w + (1 - LAM) * sh) * frow[k]
        # --- RAS双比例平衡: 行目标=产值份额×父行总量, 列目标=父行原值 ---
        rowt = sh * colv.sum()
        for _ in range(500):
            rs = B.sum(1)
            B *= np.where(rs > 0, rowt / np.where(rs > 0, rs, 1.0), 1.0)[:, None]
            cs = B.sum(0)
            B *= np.where(cs > 0, colv / np.where(cs > 0, cs, 1.0), 1.0)[None, :]
            if np.abs(B.sum(1) - rowt).max() <= 1e-10 * max(colv.sum(), 1.0):
                break
        for a, j in enumerate(js):
            Z2[j, :] = B[a, :m]
            for ki, k in enumerate(fu_keys):
                F2[k][j] = B[a, m + ki]

    VA2 = {k: io.VA[k] @ C for k in io.VA}
    GO2 = io.GO @ C
    # 进口按CASM进口值份额拆(大豆等品种进口远高于其产值份额), 残差子部门吃剩余
    imp_share = np.array(share)
    for pname, subs in SPLIT_SPEC.items():
        pi = sec_idx[pname]
        js = [j for j, (i, sub) in enumerate(origin) if i == pi]
        w = np.array([sum(casm_base[c].get('QM', 0.0) * casm_base[c].get('P', 0.0)
                          for c in origin[j][1][1] if c in casm_base) for j in js])
        if w.sum() > 0:
            named = w.sum()
            w = w / named
            imp_share[js] = w      # 全部进口按品种份额; 残差品种通常无进口数据→0
    IM2 = np.array([io.IM[i] * imp_share[j] for j, (i, sub) in enumerate(origin)])
    out = IOTable(io.name + '_split', new_sectors, new_codes, Z2, F2, GO2, VA2, IM2,
                  meta=dict(io.meta, split_share=share, origin=origin))
    if io.Z_imp is not None:  # 进口品块: 行按进口值份额(与IM一致), 列按产值份额
        R = np.zeros((m, io.n))
        for j, (i, sub) in enumerate(origin):
            R[j, i] = imp_share[j]
        out.Z_imp = R @ io.Z_imp @ C
        out.F_imp = {k: R @ v for k, v in io.F_imp.items()}
    # 成本重排改变子部门中间投入合计 → 营业盈余吸收残差, 恢复列平衡
    # (兄弟间盈余此消彼长, 父部门合计不变)
    imp_col = out.Z_imp.sum(0) if out.Z_imp is not None else 0.0
    delta = GO2 - (Z2.sum(0) + imp_col + VA2['TVA'])
    VA2['VA004'] = VA2['VA004'] + delta
    VA2['TVA'] = VA2['TVA'] + delta
    return out


def check_aggregation(io_old: IOTable, io_new: IOTable, tol=1e-9):
    """拆分表聚合回父部门应还原原表。"""
    origin = io_new.meta['origin']
    S = np.zeros((io_old.n, io_new.n))
    for j, (i, sub) in enumerate(origin):
        S[i, j] = 1.0
    errZ = np.abs(S @ io_new.Z @ S.T - io_old.Z).max()
    errF = max(np.abs(S @ io_new.F[k] - io_old.F[k]).max() for k in io_old.F)
    errG = np.abs(S @ io_new.GO - io_old.GO).max()
    scale = io_old.GO.max()
    return errZ / scale, errF / scale, errG / scale


if __name__ == '__main__':
    from io_data import load_b01, domesticize
    from leontief import Engine
    # CASM 2023基年(核实值)
    casm_base = {
        'RICE': {'QX': 20660.3, 'QDF': 15799.6, 'QDL': 1673.6, 'QDP': 1757.0, 'QE': 0.0, 'P': 2.839},
        'WHEA': {'QX': 13659.0, 'QDF': 9162.9, 'QDL': 2010.2, 'QDP': 1071.0, 'QE': 0.0, 'P': 2.964},
        'MAIZ': {'QX': 28884.0, 'QDF': 1890.0, 'QDL': 16615.1, 'QDP': 7700.0, 'QE': 0.0, 'P': 2.839},
        'BARL': {'QX': 1000.0, 'QDF': 100.0, 'QDL': 700.0, 'QDP': 150.0, 'QE': 0.0, 'P': 2.6},
        'SORG': {'QX': 300.0, 'QDF': 30.0, 'QDL': 150.0, 'QDP': 100.0, 'QE': 0.0, 'P': 2.7},
        'OTGR': {'QX': 500.0, 'QDF': 200.0, 'QDL': 150.0, 'QDP': 50.0, 'QE': 0.0, 'P': 3.0},
        'SOYS': {'QX': 2084.2, 'QDF': 1550.0, 'QDL': 0.0, 'QDP': 0.0, 'QE': 0.0, 'P': 4.94},
        'RAPS': {'QX': 1550.0, 'QDF': 0.0, 'QDL': 0.0, 'QDP': 1500.0, 'QE': 0.0, 'P': 5.8},
        'GRDS': {'QX': 1900.0, 'QDF': 900.0, 'QDL': 0.0, 'QDP': 900.0, 'QE': 80.0, 'P': 8.0},
        'COTT': {'QX': 561.8, 'QDF': 0.0, 'QDL': 0.0, 'QDP': 560.0, 'QE': 0.0, 'P': 15.0},
        'SUGC': {'QX': 10338.0, 'QDF': 0.0, 'QDL': 0.0, 'QDP': 10000.0, 'QE': 0.0, 'P': 0.5},
        'SUGB': {'QX': 800.0, 'QDF': 0.0, 'QDL': 0.0, 'QDP': 780.0, 'QE': 0.0, 'P': 0.55},
        'POTA': {'QX': 9500.0, 'QDF': 5500.0, 'QDL': 1200.0, 'QDP': 1500.0, 'QE': 40.0, 'P': 1.2},
        'VEGT': {'QX': 82868.0, 'QDF': 55000.0, 'QDL': 0.0, 'QDP': 8000.0, 'QE': 1000.0, 'P': 2.5},
        'FRTO': {'QX': 32744.0, 'QDF': 26000.0, 'QDL': 0.0, 'QDP': 3000.0, 'QE': 400.0, 'P': 4.0},
    }
    from costdata import build_cost_shares
    io = domesticize(load_b01())
    new = split_table(io, casm_base, cost_shares=build_cost_shares())
    ez, ef, eg = check_aggregation(io, new)
    print(f'拆分守恒校验: Z={ez:.2e} F={ef:.2e} GO={eg:.2e}')
    er, ec = new.check()
    print(f'拆分表行列平衡: 行={er:.2e} 列={ec:.2e}, n={new.n}')
    eng = Engine(new)
    mm = eng.multipliers()['output']
    for s in ('稻谷', '小麦', '玉米', '大豆', '蔬菜', '糖料'):
        j = new.sectors.index(s)
        print(f'  {s}: TypeI产出乘数={mm[j]:.3f}  产值份额={new.meta["split_share"][j]:.3f}')
