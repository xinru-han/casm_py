# -*- coding: utf-8 -*-
"""factors — v4要素账户: 农地要素 + 教育三档劳动力。

农地(flnd): 成本收益汇编分品种土地成本(cost_land+land_rent, 元/亩) / 亩产值
  → 品种地租份额 → 播种面积产值加权 → 农业活动的土地要素份额。
  从农业活动的 劳动者报酬+营业盈余 中拆出(统计口径地租含在混合收入中)。

技能劳动(flab-l/m/h): 普查无教育×行业交叉表, 用间接法:
  P(教育|行业) ≈ Σ_loc P(loc|行业)·P(教育|loc), loc∈{城市,镇,乡村}
  P(loc|行业) 来自表4-5a/b/c(census_emp), P(教育|loc) 来自表4-3a/b/c。
  三档: low=初中及以下, medium=高中(含中职), high=大专及以上。近似, 报告注明。
"""
import numpy as np
import xlrd
import glob
import pandas as pd

ZK = '/root/data/数据/其他宏观数据/人口普查年鉴2020/zk/html'
PANEL_DIR = '/root/paper/cost_elasticity/data'

EDU_COLS = {'未上过学': 'low', '学前教育': 'low', '小学': 'low', '初中': 'low',
            '高中': 'medium',
            '大学专科': 'high', '大学本科': 'high', '硕士': 'high', '博士': 'high'}


# ---------- 农地 ----------
def land_share_agriculture(year=2023):
    """农业活动的土地要素份额(占产出价值), 成本收益面板产值加权。"""
    shares, weights = [], []
    for f in glob.glob(f'{PANEL_DIR}/panel_*.csv'):
        df = pd.read_csv(f)
        d = df[df.year == year]
        if not len(d):
            d = df[df.year == df.year.max()]
        # 土地成本=cost_land(自营折租)+land_rent(流转租金); 产值≈q_output×价格?
        # 面板无价格列, 用 (C_var+cost_land+land_rent) 近似总成本, 地租份额=土地成本/总成本
        land = (d['cost_land'].fillna(0) + d['land_rent'].fillna(0)).mean()
        totc = d['C_var'].mean() + land
        shares.append(land / totc)
        weights.append(d['C_var'].mean() * len(d))
    w = np.array(weights) / sum(weights)
    return float((np.array(shares) * w).sum())


# ---------- 技能劳动 ----------
def _edu_dist(path):
    """一张4-3表 → {low/medium/high: 人数(总计行)}。"""
    s = xlrd.open_workbook(path).sheet_by_index(0)
    import re
    hdr = [re.sub(r'\s', '', str(s.cell_value(3, c))) for c in range(s.ncols)]
    trow = None
    for r in range(s.nrows):
        if re.sub(r'\s', '', str(s.cell_value(r, 0))) == '总计':
            trow = r
            break
    out = {'low': 0.0, 'medium': 0.0, 'high': 0.0}
    for c, h in enumerate(hdr):
        tier = EDU_COLS.get(h)
        if tier:
            v = s.cell_value(trow, c)
            if isinstance(v, (int, float)):
                out[tier] += float(v)
    tot = sum(out.values())
    return {k: v / tot for k, v in out.items()}


def skill_by_class():
    """{2位行业码: {low,medium,high}}: 官方门类口径(年鉴1-38)优先, 缺失回退间接法。"""
    try:
        return skill_by_class_official()
    except Exception:
        pass
    from census_emp import load_census, ALIAS_TO_B01
    edu = {loc: _edu_dist(f'{ZK}/B0403{sfx}.xls')
           for loc, sfx in (('city', 'a'), ('town', 'b'), ('rural', 'c'))}
    nat, city, town, rural = load_census()
    out = {}
    for code in nat:
        b01 = ALIAS_TO_B01.get(code, code)
        c, t, r = city.get(code, 0.0), town.get(code, 0.0), rural.get(code, 0.0)
        tot = c + t + r
        if tot <= 0:
            continue
        mix = {'city': c / tot, 'town': t / tot, 'rural': r / tot}
        rec = {k: sum(mix[loc] * edu[loc][k] for loc in mix)
               for k in ('low', 'medium', 'high')}
        if b01 in out:   # 归并大类按就业加权
            w0 = out[b01].pop('_w')
            out[b01] = {k: (out[b01][k] * w0 + rec[k] * tot) / (w0 + tot)
                        for k in rec}
            out[b01]['_w'] = w0 + tot
        else:
            rec['_w'] = tot
            out[b01] = rec
    for v in out.values():
        v.pop('_w', None)
    return out


# ==== 官方口径: 劳动统计年鉴2024 表1-38 全国按行业分就业人员受教育程度构成(%, 2023) ====
# 三档: low=未上过学+小学+初中, medium=高中, high=大专+本科+研究生 (MinerU OCR+人工转录)
YB138 = {  # 门类前缀区间: (low, medium, high)
    '01-05': (93.4, 5.2, 1.3),   '06-12': (45.6, 22.4, 32.1), '13-43': (61.5, 18.6, 19.9),
    '44-46': (28.9, 19.6, 51.5), '47-50': (72.9, 13.0, 14.2), '51-52': (52.0, 23.5, 24.5),
    '53-60': (55.3, 22.5, 22.1), '61-62': (65.7, 21.5, 12.8), '63-65': (10.3, 13.3, 76.3),
    '66-69': (8.3, 11.2, 80.5),  '70-70': (40.6, 23.2, 36.2), '71-72': (27.7, 17.9, 54.3),
    '73-75': (9.8, 10.5, 79.6),  '76-79': (62.1, 13.5, 24.4), '80-82': (62.5, 22.4, 15.0),
    '83-83': (12.5, 9.4, 78.2),  '84-85': (11.5, 14.0, 74.5), '86-90': (32.5, 18.7, 48.8),
    '91-96': (17.4, 14.0, 68.7),
}


def skill_by_class_official():
    """{2位码: {low,medium,high}} 劳动统计年鉴门类口径(归一化)。"""
    out = {}
    for rng, (l, m, h) in YB138.items():
        a, b = rng.split('-')
        tot = l + m + h
        for c in range(int(a), int(b) + 1):
            out[f'{c:02d}'] = {'low': l / tot, 'medium': m / tot, 'high': h / tot}
    return out


if __name__ == '__main__':
    ls = land_share_agriculture()
    print(f'农业土地要素份额(占总成本≈产值): {ls:.1%}')
    sk = skill_by_class()
    for code, nm in (('01', '农业'), ('39', '计算机电子'), ('47', '房屋建筑'),
                     ('66', '货币金融'), ('83', '教育')):
        d = sk.get(code, {})
        print(f'  {code} {nm}: low={d.get("low",0):.0%} med={d.get("medium",0):.0%} '
              f'high={d.get("high",0):.0%}')

