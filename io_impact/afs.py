# -*- coding: utf-8 -*-
"""afs — 农业食物系统(AFS)账户: 区块定义、AFS-GDP核算、系统重要性、内部关联。

区块(211部门口径, 按GB前缀/名称识别):
  AG   农林牧渔业(前缀01-05)
  FP   食品加工制造(前缀13-16: 农副食品加工/食品制造/酒饮料茶/烟草)
  FS   餐饮服务
  IN   农业专用投入(肥料/农药/农林牧渔专用机械; 饲料加工已在FP)
  DT   涉农流通运输(批发零售/运输仓储 × 食物份额, 近似)

AFS-GDP 两种口径(均为标准做法, 报告并列):
  ① 部门口径(AgGDP+): AFS部门增加值直接加总(DT按食物份额折算)
  ② 归因口径: 食物最终需求经Leontief在全经济诱发的增加值 v·L·f_food
"""
import numpy as np
from io_data import IOTable

AG_PREFIX = ('01', '02', '03', '04', '05')
FP_PREFIX = ('13', '14', '15', '16')
IN_NAMES = ('肥料', '农药', '农、林、牧、渔专用机械')
FS_NAMES = ('餐饮',)
DT_PREFIX = ('51', '52', '53', '54', '55', '56', '57', '58', '59')  # 批零+运输仓储


class AFS:
    def __init__(self, io: IOTable, engine):
        self.io, self.eng = io, engine
        self.blocks = self._identify()

    def _identify(self):
        b = {'AG': [], 'FP': [], 'FS': [], 'IN': [], 'DT': []}
        for i, (c, s) in enumerate(zip(self.io.codes, self.io.sectors)):
            if c[:2] in AG_PREFIX:
                b['AG'].append(i)
            elif c[:2] in FP_PREFIX:
                b['FP'].append(i)
            elif s in FS_NAMES:
                b['FS'].append(i)
            elif s in IN_NAMES:
                b['IN'].append(i)
            elif c[:2] in DT_PREFIX:
                b['DT'].append(i)
        return b

    @property
    def core_idx(self):
        """核心AFS部门(全权重): 农业+食品加工+餐饮+专用投入。"""
        return sorted(self.blocks['AG'] + self.blocks['FP'] + self.blocks['FS'] + self.blocks['IN'])

    def dt_food_share(self):
        """流通运输部门的食物份额: 按其对AFS部门+居民食物消费的销售占比近似。"""
        io = self.io
        afs = self.core_idx
        Z, F = io.Z, io.F
        # 食物相关需求 = 卖给AFS部门的中间投入 + 居民食物消费对应的流通量
        hh = F['FU101'] + F['FU102']
        food_hh_share = hh[self.blocks['AG'] + self.blocks['FP'] + self.blocks['FS']].sum() / hh.sum()
        shares = {}
        for i in self.blocks['DT']:
            total_use = Z[i, :].sum() + io.f_total[i]
            food_use = Z[i, afs].sum() + hh[i] * food_hh_share + 0.0
            shares[i] = min(food_use / total_use, 1.0) if total_use > 0 else 0.0
        return shares

    # ---------- ① 部门口径 AFS-GDP ----------
    def afs_gdp_sector(self):
        va = self.io.VA['TVA']
        parts = {k: va[idx].sum() for k, idx in self.blocks.items() if k != 'DT'}
        dts = self.dt_food_share()
        parts['DT'] = sum(va[i] * s for i, s in dts.items())
        parts['TOTAL'] = sum(parts.values())
        parts['share_of_gdp'] = parts['TOTAL'] / va.sum()
        return parts

    # ---------- ② 归因口径 AFS-GDP ----------
    def afs_gdp_attribution(self):
        """食物最终需求(农产品+加工食品+餐饮的最终使用)诱发的全经济增加值。"""
        f = np.zeros(self.io.n)
        food_idx = self.blocks['AG'] + self.blocks['FP'] + self.blocks['FS']
        f[food_idx] = self.io.f_total[food_idx]
        va_induced = self.eng.v * (self.eng.L @ f)
        return {'total': va_induced.sum(),
                'share_of_gdp': va_induced.sum() / self.io.VA['TVA'].sum(),
                'by_sector': va_induced}

    # ---------- 系统重要性与内部结构 ----------
    def extraction(self):
        return self.eng.hypothetical_extraction(self.core_idx)

    def block_flow_table(self):
        """AFS区块间流量迷你表(含REST=其余经济): 行卖给列。万元。"""
        keys = ['AG', 'FP', 'FS', 'IN', 'DT']
        idx = {k: self.blocks[k] for k in keys}
        all_afs = set(sum(idx.values(), []))
        idx['REST'] = [i for i in range(self.io.n) if i not in all_afs]
        keys.append('REST')
        m = len(keys)
        T = np.zeros((m, m))
        for a, ka in enumerate(keys):
            for b, kb in enumerate(keys):
                T[a, b] = self.io.Z[np.ix_(idx[ka], idx[kb])].sum()
        return keys, T

    def report(self):
        g1 = self.afs_gdp_sector()
        g2 = self.afs_gdp_attribution()
        he = self.extraction()
        lines = ['=== 农业食物系统(AFS)账户, 2023 ===']
        lines.append(f'① 部门口径 AFS-GDP = {g1["TOTAL"]/1e8:.2f}万亿元 '
                     f'(占GDP {g1["share_of_gdp"]:.1%})')
        for k, lab in [('AG', '农业'), ('FP', '食品加工'), ('FS', '餐饮'),
                       ('IN', '专用投入'), ('DT', '涉农流通(食物份额)')]:
            lines.append(f'    {lab:<12} {g1[k]/1e8:8.2f}万亿元')
        lines.append(f'② 归因口径(食物最终需求诱发) = {g2["total"]/1e8:.2f}万亿元 '
                     f'(占GDP {g2["share_of_gdp"]:.1%})')
        lines.append(f'③ 假设抽取核心AFS: 全经济总产出损失 {he["loss"]/1e8:.2f}万亿元 '
                     f'({he["loss_share"]:.1%})')
        return '\n'.join(lines)


if __name__ == '__main__':
    from io_data import load_b01, domesticize
    from leontief import Engine
    io = domesticize(load_b01())
    a = AFS(io, Engine(io))
    print({k: len(v) for k, v in a.blocks.items()})
    print(a.report())
    keys, T = a.block_flow_table()
    print('\nAFS区块间流量(万亿元, 行→列):')
    print('        ' + ''.join(f'{k:>8}' for k in keys))
    for i, k in enumerate(keys):
        print(f'{k:<8}' + ''.join(f'{T[i,j]/1e8:8.2f}' for j in range(len(keys))))
