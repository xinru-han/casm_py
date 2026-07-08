# -*- coding: utf-8 -*-
"""costdata — 从成本收益面板(全国农产品成本收益资料汇编口径)提取品种投入强度。

输出 {子部门名: {成本项: 每元产值的成本(元)}}, 供 disagg 列拆分重排关键投入行。
成本项对应: 化肥费=cost_fert, 农药费≈cost_other(汇编未单列, 代理并注明),
           机械作业费=cost_mach(含燃料动力)。
数据: /root/paper/cost_elasticity/data/panel_*.csv (省级面板, 2023年取省均值)
"""
import glob
import numpy as np
import pandas as pd

PANEL_DIR = '/root/paper/cost_elasticity/data'
# 面板crop → B层子部门(多crop按产值加权)
CROP_TO_SUB = {
    'rice_early_indica': '稻谷', 'rice_mid_indica': '稻谷',
    'rice_late_indica': '稻谷', 'rice_japonica': '稻谷',
    'wheat': '小麦', 'corn': '玉米', 'soybean': '大豆',
    'rapeseed': '油料', 'peanut': '油料', 'cotton': '棉花',
}
# CASM价格(元/kg)算产值分母
SUB_PRICE = {'稻谷': 2.839, '小麦': 2.964, '玉米': 2.839, '大豆': 4.94,
             '油料': 6.5, '棉花': 15.0}
COST_KEYS = {'化肥费': 'cost_fert', '农药费': 'cost_other', '机械作业费': 'cost_mach',
             '燃料动力费': 'cost_mach'}


def build_cost_shares(year=2023):
    recs = []
    for f in glob.glob(f'{PANEL_DIR}/panel_*.csv'):
        df = pd.read_csv(f)
        crop = df['crop'].iloc[0]
        if crop not in CROP_TO_SUB:
            continue
        d = df[df.year == year]
        if not len(d):
            d = df[df.year == df.year.max()]
        m = d[['cost_labor', 'cost_mach', 'cost_fert', 'cost_seed',
               'cost_other', 'q_output']].mean()
        recs.append({'sub': CROP_TO_SUB[crop], **m.to_dict()})
    df = pd.DataFrame(recs)
    out = {}
    for sub, g in df.groupby('sub'):
        p = SUB_PRICE.get(sub)
        rev = (g['q_output'] * p).values          # 元/亩 产值
        w = rev / rev.sum()
        out[sub] = {ck: float((g[col].values / rev * w).sum() / w.sum())
                    for ck, col in COST_KEYS.items()}
    return out


if __name__ == '__main__':
    cs = build_cost_shares()
    print(f"{'子部门':<6}{'化肥费':>10}{'农药费(代理)':>12}{'机械作业费':>12}  (元成本/元产值)")
    for s, d in cs.items():
        print(f"{s:<6}{d['化肥费']:>10.3f}{d['农药费']:>12.3f}{d['机械作业费']:>12.3f}")
