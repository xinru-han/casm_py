# -*- coding: utf-8 -*-
"""bridge — CASM ↔ IO 接口: 商品映射 + 双通道冲击构造(防重复计算)。

防重复计算的冲击口径(硬约束):
  CASM输出的产量/消费/贸易/价格是同一均衡的联立结果, 只取"最终需求恒等式"分量:
    数量通道  Δf(万元) = (ΔQDF·φ_dom + ΔQE + ΔSTV − ΔQM·(1−φ...)) 简化为
              Δf = (ΔQDF + ΔQE + ΔSTV − ΔQM) × p_base
      — 食用消费/出口/库存是最终使用, 进口变化作供给漏损调整(负号);
      — 饲料(QDL)/加工(QDP/QDC)/种子/损耗是中间用途, 不进Δf, 由Leontief自动波及。
    价格通道  CASM各商品Δp/p → 映射IO部门的外生价格变化(按商品产值加权),
              其余部门价格内生, 得下游价格传导与城乡生活成本。
  两通道结果分开呈现, 不相加。

单位换算: 数量万吨 × 价格元/kg → 万元:  1万吨×1元/kg = 1000万元。
"""
import numpy as np

Q2VAL = 1000.0  # 万吨×(元/kg) → 万元

# CASM基础商品 → (农业原料部门, 加工品部门或None)
# 聚合商品(GRAIN/CERE/MEAT/OILP/OILS/FRUT/BEAN)不映射, 避免重复计入
CASM_MAP = {
    'RICE': ('谷物', '谷物磨制品'),   'WHEA': ('谷物', '谷物磨制品'),
    'MAIZ': ('谷物', None),          'BARL': ('谷物', None),
    'SORG': ('谷物', None),          'OTGR': ('谷物', None),
    'POTA': ('其他农产品', None),     'COTT': ('其他农产品', None),
    'SOYS': ('其他农产品', None),     'RAPS': ('其他农产品', None),
    'GRDS': ('其他农产品', None),
    'SUGC': ('其他农产品', None),     'SUGB': ('其他农产品', None),
    'VEGT': ('其他农产品', '蔬菜、菌类、水果和坚果加工品'),
    'FRTO': ('其他农产品', '蔬菜、菌类、水果和坚果加工品'),
    'SOYO': ('植物油加工品', None),   'RAPO': ('植物油加工品', None),
    'GRDO': ('植物油加工品', None),
    'SOYM': ('饲料加工品', None),     'RAPM': ('饲料加工品', None),
    'GRDM': ('饲料加工品', None),
    'SUGA': ('糖及糖制品', None),
    'PIGM': ('屠宰及肉类加工品', None), 'CATM': ('屠宰及肉类加工品', None),
    'SHGM': ('屠宰及肉类加工品', None), 'CHKM': ('屠宰及肉类加工品', None),
    'EGGS': ('家禽', None),
    'MILK': ('牲畜和其他畜牧产品', '乳制品'),
    'FISH': ('水产养殖产品', '水产加工品'),
    # 活畜口径(产量冲击才用, 消费冲击用肉类口径)
    'PIGT': ('牲畜和其他畜牧产品', None), 'CATT': ('牲畜和其他畜牧产品', None),
    'SHGT': ('牲畜和其他畜牧产品', None), 'CHKT': ('家禽', None),
}


def make_map_b(sectors):
    """B层拆分表的商品映射: 品种映射到自己的子部门, 其余沿用A层映射。"""
    from disagg import SPLIT_SPEC
    mp = dict(CASM_MAP)
    for parent, subs in SPLIT_SPEC.items():
        for name, coms in subs:
            if name not in sectors:
                continue
            for c in coms:
                raw0, proc0 = CASM_MAP.get(c, (None, None))
                mp[c] = (name, proc0)
    return mp


class Bridge:
    def __init__(self, io, cmap=None):
        self.io = io
        self.map = cmap if cmap is not None else CASM_MAP
        self.sec_idx = {s: i for i, s in enumerate(io.sectors)}
        # 食用消费在(原料, 加工)两部门间的分摊: 按基年居民消费列的相对规模
        hh = io.F['FU101'] + io.F['FU102']
        self._hh = hh

    def _split(self, raw, proc):
        """Δ食用 在原料/加工部门的分摊份额。无加工部门→全给原料。"""
        if proc is None:
            return 1.0, 0.0
        h_raw, h_proc = self._hh[self.sec_idx[raw]], self._hh[self.sec_idx[proc]]
        tot = h_raw + h_proc
        return (h_raw / tot, h_proc / tot) if tot > 0 else (1.0, 0.0)

    # ---------- 数量通道 ----------
    def demand_shock(self, base, scen):
        """Δf向量(万元)。base/scen: {commodity: {'QDF','QE','QM','STV','P',...}} 万吨、元/kg。

        Δf_c = (ΔQDF + ΔQE + ΔSTV − ΔQM) × p_base, 分摊到映射部门。
        中间用途(QDL/QDP/QDC/QDS/QDW)刻意排除 — Leontief自动波及, 防重复计算。
        """
        df = np.zeros(self.io.n)
        detail = {}
        for c, m in self.map.items():
            if c not in scen or c not in base:
                continue
            b, s = base[c], scen[c]
            p = b.get('P', 0.0)
            if p <= 0:
                continue
            d_food = s.get('QDF', 0) - b.get('QDF', 0)
            d_ex = s.get('QE', 0) - b.get('QE', 0)
            d_stv = s.get('STV', 0) - b.get('STV', 0)
            d_im = s.get('QM', 0) - b.get('QM', 0)
            val = (d_food + d_ex + d_stv - d_im) * p * Q2VAL
            if val == 0:
                continue
            raw, proc = m
            w_raw, w_proc = self._split(raw, proc)
            # 食用按分摊; 出口/库存/进口调整记在原料(加工品商品本身映射到加工部门)
            df[self.sec_idx[raw]] += (d_food * w_raw + d_ex + d_stv - d_im) * p * Q2VAL
            if proc is not None:
                df[self.sec_idx[proc]] += d_food * w_proc * p * Q2VAL
            detail[c] = {'d_food': d_food, 'd_ex': d_ex, 'd_stv': d_stv,
                         'd_im': d_im, 'value_wan': val}
        return df, detail

    # ---------- 价格通道 ----------
    def price_shock(self, base, scen):
        """{IO部门idx: Δp/p}. 部门价格变化 = Σ_c (商品产值/部门总产出)·Δp_c/p_c。

        用IO部门基年总产出作分母稀释: 部门内未被CASM覆盖的产品(如蔬果之于
        "其他农产品")价格视为不变, 避免把单一商品涨幅放大成全部门涨幅。
        """
        num = {}
        for c, (raw, _) in self.map.items():
            if c not in scen or c not in base:
                continue
            p0, p1 = base[c].get('P', 0), scen[c].get('P', 0)
            q0 = base[c].get('QX', 0)
            if p0 <= 0 or q0 <= 0:
                continue
            i = self.sec_idx[raw]
            num[i] = num.get(i, 0.0) + q0 * p0 * Q2VAL * (p1 / p0 - 1.0)
        return {i: v / self.io.GO[i] for i, v in num.items()
                if self.io.GO[i] > 0 and v != 0}

    def import_cost_shock(self, imp_dp, base):
        """进口价格通道: {commodity: Δp_imp/p_imp} → (部门成本冲击dv_bar, 城乡生活成本直接效应)。

        按CASM用途结构第一性构造(不经Z_imp行归属, 避免同父部门品种间串扰):
          压榨/加工用 → 对应加工部门成本;  饲料用 → 饲料加工品成本;
          食用 → 城乡居民进口食品直接涨价(计入生活成本, 不进部门成本)。
        dv_j += 进口值×用途份额×Δp / GO_j
        """
        from disagg import SPLIT_SPEC, DEST_PROC, DEST_FEED
        io = self.io
        sub_of = {c: nm for subs in SPLIT_SPEC.values() for nm, coms in subs for c in coms}
        dv = np.zeros(io.n)
        col_u = col_r = 0.0
        y_u, y_r = io.F['FU102'].sum(), io.F['FU101'].sum()
        for c, dpc in imp_dp.items():
            if c not in base:
                continue
            b = base[c]
            im_val = b.get('QM', 0) * b.get('P', 0) * Q2VAL
            if im_val <= 0:
                continue
            uses = {'proc': b.get('QDP', 0) + b.get('QDC', 0),
                    'feed': b.get('QDL', 0), 'food': b.get('QDF', 0)}
            tot = sum(uses.values())
            if tot <= 0:
                continue
            proc_dest = DEST_PROC.get(sub_of.get(c, ''), None)
            if proc_dest is None and c in self.map:      # 加工品商品(SUGA等)直接映射部门
                proc_dest = self.map[c][0]
            for key, dest in (('proc', proc_dest), ('feed', DEST_FEED)):
                if dest in self.sec_idx and uses[key] > 0:
                    j = self.sec_idx[dest]
                    dv[j] += im_val * (uses[key] / tot) * dpc / max(io.GO[j], 1e-9)
            if uses['food'] > 0:                          # 进口食品直接进居民篮子
                fv = im_val * (uses['food'] / tot) * dpc
                raw = self.map.get(c, (None,))[0]
                if raw in self.sec_idx:
                    i = self.sec_idx[raw]
                    hu, hr = io.F['FU102'][i], io.F['FU101'][i]
                    hh = hu + hr
                    wu = hu / hh if hh > 0 else 0.65
                else:
                    wu = 0.65
                col_u += fv * wu / y_u
                col_r += fv * (1 - wu) / y_r
        return dv, {'col_urban_direct': col_u, 'col_rural_direct': col_r}

    # ---------- CASM结果适配 ----------
    @staticmethod
    def scenario_from_sheets(sheets, year):
        """从 CASM Output.all_sheets() (商品sheet: 行=指标, 列=年份) 提取一年的口径dict。"""
        rows = {'QX': 'PRODUCTION',
                'QDL': 'FEED DEMAND', 'QDP': 'PROCESSING DEMAND',
                'QDC': 'CRUSH DEMAND', 'QDS': 'SEED DEMAND',
                'QM': None, 'QE': None, 'STV': 'STOCK CHANGE'}
        prices = sheets.get('PRICX')                     # 元/吨
        out = {}
        for name, df in sheets.items():
            if not name.endswith('X') or len(name) < 5 or name == 'PRICX':
                continue
            c = name[:-1]
            if c not in CASM_MAP:
                continue
            col = str(year)
            if col not in df.columns:
                continue
            rec = {}
            for k, r in rows.items():
                if r and r in df.index:
                    rec[k] = float(df.loc[r, col])
            for r in df.index:                           # 食用行名有后缀变体
                if str(r).startswith('TOTAL FOOD DEMAND'):
                    rec['QDF'] = float(df.loc[r, col])
                    break
            if prices is not None and c in prices.index and col in prices.columns:
                rec['P'] = float(prices.loc[c, col]) / 1000.0   # 元/吨→元/kg
            # 贸易: 用净进口行拆(CASM出口普遍为0)
            for r, k in (('NET IMPORT', 'QM'), ('NET EXPORT', 'QE')):
                if r in df.index:
                    v = float(df.loc[r, col])
                    if k == 'QM':
                        rec['QM'] = max(v, 0.0)
                        rec['QE'] = max(-v, 0.0)
                        break
                    rec['QE'] = max(v, 0.0)
                    rec['QM'] = max(-v, 0.0)
                    break
            out[c] = rec
        return out


if __name__ == '__main__':
    from io_data import load_b01, domesticize
    from leontief import Engine
    io = domesticize(load_b01())
    eng, br = Engine(io), Bridge(io)

    # --- 演示情景(手工): 大豆进口减少1000万吨、国产大豆增产600万吨(食用+300,库存+? ) ---
    base = {'SOYS': {'QX': 2084.2, 'QDF': 1550.0, 'QM': 9849.0, 'QE': 0.0, 'STV': 678.1, 'P': 4.94},
            'MAIZ': {'QX': 28884.0, 'QDF': 1890.0, 'QM': 2712.1, 'QE': 0.0, 'STV': 3820.8, 'P': 2.839}}
    scen = {'SOYS': {'QX': 2684.2, 'QDF': 1850.0, 'QM': 8849.0, 'QE': 0.0, 'STV': 978.1, 'P': 5.30},
            'MAIZ': {'QX': 28884.0, 'QDF': 1890.0, 'QM': 2712.1, 'QE': 0.0, 'STV': 3820.8, 'P': 2.839}}
    df, det = br.demand_shock(base, scen)
    print('数量通道 Δf 非零部门:')
    for i in np.nonzero(df)[0]:
        print(f'  {io.sectors[i]}: {df[i]/1e4:.1f}亿元')
    r = eng.impact(df)
    print(f'ΔX合计={r["dX"].sum()/1e4:.0f}亿元  ΔGDP={r["dVA"].sum()/1e4:.0f}亿元  '
          f'Δ劳动报酬={r["dW"].sum()/1e4:.0f}亿元')
    dp = br.price_shock(base, scen)
    print('价格通道 外生冲击:', {io.sectors[i]: f'{v:+.2%}' for i, v in dp.items()})
    p = eng.price_impact(dp_exog=dp)
    top = np.argsort(-np.abs(p))[:8]
    print('传导后各部门价格变化(前8):')
    for i in top:
        print(f'  {io.sectors[i]}: {p[i]:+.3%}')
    hh_u = io.F['FU102'] / io.F['FU102'].sum()
    hh_r = io.F['FU101'] / io.F['FU101'].sum()
    print(f'生活成本: 城镇 {eng.cost_of_living(p, hh_u):+.4%}  农村 {eng.cost_of_living(p, hh_r):+.4%}')
