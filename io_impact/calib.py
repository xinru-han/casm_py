# -*- coding: utf-8 -*-
"""calib — 双尺度校准: 211部门(b01)聚合到42部门, 与官方非竞争型b04对比。

用途:
  1. 验证 211→42 行业映射正确(聚合GO应与b04一致)
  2. 检验"比例剔除进口"近似的国产乘数 vs 官方非竞争型真值, 给出校正因子
"""
import numpy as np
from io_data import load_b01, load_b04, domesticize, aggregate
from leontief import Engine

# GB/T 4754 两位码 → 42部门序号(1基)
PREFIX_TO_42 = {}
_spec = {1: ['01', '02', '03', '04', '05'], 2: ['06'], 3: ['07'], 4: ['08', '09'],
         5: ['10', '11', '12'], 6: ['13', '14', '15', '16'], 7: ['17'], 8: ['18', '19'],
         9: ['20', '21'], 10: ['22', '23', '24'], 11: ['25'], 12: ['26', '27', '28', '29'],
         13: ['30'], 14: ['31', '32'], 15: ['33'], 16: ['34'], 17: ['35'], 18: ['36', '37'],
         19: ['38'], 20: ['39'], 21: ['40'], 22: ['41', '42'], 23: ['43'], 24: ['44'],
         25: ['45'], 26: ['46'], 27: ['47', '48', '49', '50'], 28: ['51', '52'],
         29: ['53', '54', '55', '56', '57', '58', '59', '60'], 30: ['61', '62'],
         31: ['63', '64', '65'], 32: ['66', '67', '68', '69'], 33: ['70'], 34: ['71', '72'],
         35: ['73'], 36: ['74', '75'], 37: ['76', '77', '78', '79'], 38: ['80', '81', '82'],
         39: ['83'], 40: ['84', '85'], 41: ['86', '87', '88', '89', '90'],
         42: ['91', '92', '93', '94', '95']}
for g, pfs in _spec.items():
    for pf in pfs:
        PREFIX_TO_42[pf] = g - 1          # 0基


def mapping_211_to_42(codes):
    return {i: PREFIX_TO_42[c[:2]] for i, c in enumerate(codes)}


def run():
    b1, b4 = load_b01(), load_b04()
    mp = mapping_211_to_42(b1.codes)
    agg = aggregate(b1, mp, b4.sectors)

    # --- 1. 聚合GO对比 ---
    rel = (agg.GO - b4.GO) / b4.GO
    print('=== 211聚合 vs b04 官方42部门 总产出 ===')
    print(f'最大相对偏差 {np.abs(rel).max():.2e}  (>1e-6 的部门数: {(np.abs(rel) > 1e-6).sum()})')
    for i in np.where(np.abs(rel) > 1e-6)[0]:
        print(f'  {b4.sectors[i]}: 聚合={agg.GO[i]/1e8:.3f} 官方={b4.GO[i]/1e8:.3f} 偏差={rel[i]:+.2%}')

    # --- 2. 国产乘数对比: 比例剔除近似 vs 官方非竞争 ---
    d1 = domesticize(b1)
    agg_d = aggregate(d1, mp, b4.sectors)
    m_approx = Engine(agg_d).multipliers()['output']
    m_true = Engine(b4).multipliers()['output']
    ratio = m_true / m_approx
    print('\n=== 国产品 Type I 产出乘数: 比例剔除近似 vs 官方非竞争 ===')
    print(f'{"部门":<24}{"近似":>8}{"官方":>8}{"官方/近似":>10}')
    order = np.argsort(-np.abs(ratio - 1))
    for i in order[:8]:
        print(f'{b4.sectors[i]:<24}{m_approx[i]:8.3f}{m_true[i]:8.3f}{ratio[i]:10.3f}')
    print(f'... 全体: 均值比 {ratio.mean():.3f}, 中位数 {np.median(ratio):.3f}, '
          f'农林牧渔 {ratio[0]:.3f}, 食品烟草 {ratio[5]:.3f}')
    return {'mapping': mp, 'ratio_42': ratio, 'b4': b4, 'agg_d': agg_d}


if __name__ == '__main__':
    run()
