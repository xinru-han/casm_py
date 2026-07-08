# -*- coding: utf-8 -*-
"""hh_quintile — v4住户: 城乡×五等份10类代表性住户。

收入: 住户调查年鉴2024 表1-2-4/1-3-4 (城镇/农村五等份人均可支配收入, 2023)
消费: 年鉴无五等份消费 → 分省Engel曲线近似:
  统计年鉴2024 6-25/6-31(分省收入) × 6-27/6-33(分省消费支出) × 6-21等(八大类构成)
  拟合 APC 与八大类份额对 ln(收入) 的横截面关系 → 按五等份收入预测,
  再定标使 Σ(人口×消费) = 城乡总消费。近似, 报告注明。
人口: 城乡常住人口各均分5组(住户五等份为户等分, 以人近似, IFPRI同法)。
"""
import re
import numpy as np
from xlscrypt import sheet_rows

HS = '/root/data/数据/其他宏观数据/中国住户调查年鉴2024/中国住户调查年鉴2024（excel）'
YB = '/root/data/数据/其他宏观数据/中国统计年鉴2024/中国统计年鉴2024（excel）'
POP_URBAN, POP_RURAL = 93267.0, 47700.0     # 万人

CATS = ['食品烟酒', '衣着', '居住', '生活用品及服务', '交通通信',
        '教育文化娱乐', '医疗保健', '其他用品及服务']


def quintile_income():
    """{'urban': [5组收入(元), 低→高], 'rural': [...]} 2023。"""
    files = {'urban': '1-2-4 城镇居民按收入五等份分组的人均可支配收入.xls',
             'rural': '1-3-4 农村居民按收入五等份分组的人均可支配收入.xls'}
    out = {}
    for k, fn in files.items():
        rows = sheet_rows(f'{HS}/{fn}')
        hdr = [str(x) for x in rows[2]]
        c23 = next(i for i, h in enumerate(hdr) if '2023' in h)
        vals = []
        for r in rows[3:]:
            if '20%' in str(r[0]):
                vals.append(float(r[c23]))
        assert len(vals) == 5, vals
        out[k] = vals
    return out


def _prov_table(fn, label_col=0):
    """分省表 → {省: [数值...]}, 跳过全国行返回其单独值。"""
    rows = sheet_rows(f'{YB}/{fn}')
    data, national, hdr = {}, None, None
    for r in rows:
        lbl = re.sub(r'\s', '', str(r[label_col]))
        vals = []
        for x in r[1:]:
            try:
                vals.append(float(str(x).replace(',', '')))
            except ValueError:
                vals.append(np.nan)
        if lbl in ('全国', '全國'):
            national = vals
        elif lbl and len(lbl) <= 4 and not any(w in lbl for w in ('地区', '单位', '项目', '注')):
            if any(np.isfinite(v) for v in vals):
                data[lbl] = vals
    return data, national


def _fit_engel(inc_fn, exp_fn, comp_fn):
    """分省: ln收入 → (APC, 八大类份额)。返回预测函数 predict(income元)。"""
    inc, _ = _prov_table(inc_fn)     # 列0=可支配收入合计
    exp_, _ = _prov_table(exp_fn)    # 消费支出(元), 取2023列(最后有效列)
    comp, _ = _prov_table(comp_fn)   # 八大类构成: 列=支出额或构成
    provs = sorted(set(inc) & set(exp_) & set(comp))
    x, apc, shares = [], [], []
    for p in provs:
        y = inc[p][0]
        e = next((v for v in exp_[p] if np.isfinite(v)), np.nan)
        cv = [v for v in comp[p] if np.isfinite(v)]
        if not (np.isfinite(y) and np.isfinite(e)) or len(cv) < 9:
            continue
        tot, cats = cv[0], np.array(cv[1:9])
        x.append(np.log(y))
        apc.append(e / y)
        shares.append(cats / cats.sum())
    x, apc, shares = np.array(x), np.array(apc), np.array(shares)
    X = np.column_stack([np.ones_like(x), x])
    b_apc = np.linalg.lstsq(X, apc, rcond=None)[0]
    b_sh = np.linalg.lstsq(X, shares, rcond=None)[0]      # (2, 8)

    def predict(income):
        z = np.array([1.0, np.log(income)])
        a = float(np.clip(z @ b_apc, 0.35, 0.98))
        s = np.clip(z @ b_sh, 0.01, None)
        return a, s / s.sum()
    return predict


def households():
    """返回10类住户: [{'name','pop万','income元','cons元','shares(8,)'}...] 定标到城乡总消费。"""
    qinc = quintile_income()
    preds = {
        'urban': _fit_engel('6-25 分地区城镇居民人均可支配收入来源(2023年).xls',
                            '6-26 分地区城镇居民人均消费支出.xls',
                            '6-27 分地区城镇居民人均消费支出构成(2023年).xls'),
        'rural': _fit_engel('6-31 分地区农村居民人均可支配收入来源(2023年).xls',
                            '6-32 分地区农村居民人均消费支出.xls',
                            '6-33 分地区农村居民人均消费支出构成(2023年).xls'),
    }
    pops = {'urban': POP_URBAN / 5, 'rural': POP_RURAL / 5}
    # 城乡总消费定标基准(住户调查2023人均消费支出: 城镇32994元/农村18175元)
    agg_cons = {'urban': 32994.0, 'rural': 18175.0}
    out = []
    for k in ('urban', 'rural'):
        recs = []
        for q, inc in enumerate(qinc[k]):
            apc, sh = preds[k](inc)
            recs.append({'name': f'hhd-{"u" if k=="urban" else "r"}{q+1}',
                         'pop': pops[k], 'income': inc, 'cons': apc * inc, 'shares': sh})
        # 定标: Σpop×cons = pop×人均总消费
        scale = agg_cons[k] / (sum(r['cons'] for r in recs) / 5)
        for r in recs:
            r['cons'] *= scale
        out += recs
    return out


if __name__ == '__main__':
    hh = households()
    print(f"{'住户':<8}{'人口万':>8}{'收入':>8}{'消费':>8}{'储蓄率':>7}{'食品份额':>8}")
    for r in hh:
        sr = 1 - r['cons'] / r['income']
        print(f"{r['name']:<8}{r['pop']:8.0f}{r['income']:8.0f}{r['cons']:8.0f}"
              f"{sr:7.1%}{r['shares'][0]:8.1%}")
    tot_c = sum(r['pop'] * r['cons'] for r in hh) / 1e4  # 亿元
    print(f'住户消费合计: {tot_c/1e4:.2f}万亿元 (对标居民最终消费~53万亿量级, 调查口径偏低为正常)')
