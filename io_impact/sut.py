# -*- coding: utf-8 -*-
"""sut — 2023供给使用表数据层(IFPRI式SAM的核心): 活动×商品 + margins + 产品税。

b02 供给表: 70产品×60行业 make矩阵(生产者/基本价) + 进口IM + 产品税TP +
            贸易运输费用Margins + 购买者价供给合计
b03 使用表: 70产品×60行业 中间使用 + 最终使用(购买者价) + 分行业增加值块

购买者价→基本价: 各产品行按统一比率剥离 margins 与产品税(比例法),
剥离出的 margins 计入 trc 账户, 产品税计入 stax 账户。
校验: ①产品供给=使用(购买者价) ②Margins列总和=贸易/运输产品margins负项之和
      ③行业总投入=总产出
"""
import numpy as np
import xlrd

DATA = '/root/data/数据/2023投入产出表'
NP_, NA = 70, 60          # 产品数, 行业(活动)数

# b02 布局: 行5..74=70产品, 列2..61=60行业, 62=Sub-total, 63=IM, 64=TP, 65=Margins, 66=SupplyPur
B02_R0, B02_C0 = 5, 2
# b03 布局: 行6..75=70产品, 列3..62=60行业, 之后最终使用列; 行77..81=VA块; 82=TI
B03_R0, B03_C0 = 6, 3
B03_FU = {'FU101': None, 'FU102': None}   # 动态定位表头


def _num(s, r, c):
    v = s.cell_value(r, c)
    return float(v) if isinstance(v, (int, float)) else 0.0


class SUT:
    def __init__(self):
        s2 = xlrd.open_workbook(f'{DATA}/b02.xls').sheet_by_index(0)
        s3 = xlrd.open_workbook(f'{DATA}/b03.xls').sheet_by_index(0)
        self.products = [str(s2.cell_value(B02_R0 + i, 0)).strip().replace('\n', '')
                         for i in range(NP_)]
        self.activities = [str(s2.cell_value(3, B02_C0 + j)).strip().replace('\n', '')
                           for j in range(NA)]
        # 供给表
        self.V = np.array([[_num(s2, B02_R0 + i, B02_C0 + j) for j in range(NA)]
                           for i in range(NP_)])          # (产品, 行业) 国内产出
        self.dom = self.V.sum(1)                           # 国内产品供给(基本价)
        self.IM = np.array([_num(s2, B02_R0 + i, 63) for i in range(NP_)])
        self.TP = np.array([_num(s2, B02_R0 + i, 64) for i in range(NP_)])
        self.MG = np.array([_num(s2, B02_R0 + i, 65) for i in range(NP_)])
        self.SUP = np.array([_num(s2, B02_R0 + i, 66) for i in range(NP_)])  # 购买者价
        # 使用表(购买者价)
        self.U_pur = np.array([[_num(s3, B03_R0 + i, B03_C0 + j) for j in range(NA)]
                               for i in range(NP_)])
        # 最终使用列: 动态找表头
        hdr = [str(s3.cell_value(5, c)).strip() for c in range(s3.ncols)]
        self.fu_cols = {}
        for code in ('FU101', 'FU102', 'THC', 'FU103', 'FU201', 'FU202', 'EX', 'TFU'):
            if code in hdr:
                self.fu_cols[code] = hdr.index(code)
        self.F_pur = {k: np.array([_num(s3, B03_R0 + i, c) for i in range(NP_)])
                      for k, c in self.fu_cols.items() if k not in ('THC', 'TFU')}
        self.TUSE = np.array([_num(s3, B03_R0 + i, hdr.index('T-use')) for i in range(NP_)]) \
            if 'T-use' in hdr else None
        # 分行业增加值块
        va_rows = {}
        for r in range(NP_ + B03_R0, s3.nrows):
            code = str(s3.cell_value(r, 2)).strip()
            if code in ('VA001', 'VA002', 'VA003', 'VA004', 'TVA', 'TII', 'TI'):
                va_rows[code] = r
        self.VA = {k: np.array([_num(s3, r, B03_C0 + j) for j in range(NA)])
                   for k, r in va_rows.items()}

        # 购买者价→基本价剥离比率(margins率/产品税率, 对margins为正的产品)
        base_sup = self.dom + self.IM                      # 基本价供给
        with np.errstate(divide='ignore', invalid='ignore'):
            self.r_mg = np.where((base_sup > 0) & (self.MG > 0), self.MG / (base_sup + self.TP + np.maximum(self.MG, 0)), 0.0)
            self.r_tp = np.where(base_sup > 0, self.TP / (base_sup + self.TP + np.maximum(self.MG, 0)), 0.0)

    def strip_purchaser(self, col_pur):
        """把购买者价的一列使用拆成(基本价, margins, 产品税)。"""
        mg = col_pur * self.r_mg
        tp = col_pur * self.r_tp
        return col_pur - mg - tp, mg, tp

    def margin_suppliers(self):
        """{产品idx: 份额} margins由哪些产品供给(b02 Margins负项, 即贸易/运输)。"""
        neg = np.where(self.MG < 0, -self.MG, 0.0)
        tot = neg.sum()
        return {i: neg[i] / tot for i in np.nonzero(neg)[0]}, tot

    def check(self):
        out = {}
        # ① 购买者价供给 = 基本价国产+进口+税+margins
        sup2 = self.dom + self.IM + self.TP + self.MG
        out['supply_id'] = np.abs(sup2 - self.SUP).max() / self.SUP.max()
        # ② margins 正负相抵
        out['margins_net'] = abs(self.MG.sum()) / max(np.abs(self.MG).max(), 1.0)
        # ③ 行业: 中间投入+增加值 = 总投入; 总投入 = make列和
        ti = self.U_pur.sum(0) + self.VA['TVA']
        out['industry_bal'] = np.abs(ti - self.VA['TI']).max() / self.VA['TI'].max()
        out['make_vs_ti'] = np.abs(self.V.sum(0) - self.VA['TI']).max() / self.VA['TI'].max()
        # ④ 产品: 供给 = 使用(购买者价)
        if self.TUSE is not None:
            out['prod_bal'] = np.abs(self.SUP - self.TUSE).max() / self.SUP.max()
        return out


if __name__ == '__main__':
    t = SUT()
    print('产品70:', t.products[:5], '…')
    print('活动60:', t.activities[:5], '…')
    for k, v in t.check().items():
        print(f'  {k}: {v:.2e}')
    ms, tot = t.margin_suppliers()
    print(f'margins总额 {tot/1e8:.2f}万亿, 供给方:',
          {t.products[i]: f'{s:.1%}' for i, s in ms.items()})
    i_ag = t.products.index('农产品')
    print(f'农产品: 国产{t.dom[i_ag]/1e8:.2f}万亿 进口{t.IM[i_ag]/1e8:.2f}万亿 '
          f'margins率{t.r_mg[i_ag]:.1%} 产品税率{t.r_tp[i_ag]:.1%}')
