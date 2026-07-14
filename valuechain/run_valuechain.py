# -*- coding: utf-8 -*-
"""run_valuechain — 跑全套价值链核算, 输出 output/*.csv + 价值链核算报告.md"""
import os, csv
import numpy as np
import valuechain as vc

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')
os.makedirs(OUT, exist_ok=True)


def wcsv(name, rows, fields=None):
    if not rows:
        return
    fields = fields or list(rows[0].keys())
    with open(os.path.join(OUT, name), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    print('->', name, len(rows), '行')


def main():
    layer = vc.load_layer()
    io = layer['io']
    print('B层部门数:', io.n)

    # 1. food dollar(宽口径含酒饮茶 + 窄口径)
    fd = vc.food_dollar(layer)
    fdn = vc.food_dollar(layer, narrow=True)
    rows = []
    for scope, d in (('宽口径(含酒饮茶)', fd), ('窄口径(不含酒饮茶)', fdn)):
        for tag in ('FAH', 'FAFH', 'ALL'):
            for st, v in d[tag]['shares'].items():
                rows.append({'口径': scope, '篮子': tag, '环节': st, '份额': round(v, 5),
                             '支出_万亿': round(d[tag]['E_万亿'], 3)})
    wcsv('food_dollar.csv', rows)

    # 2. 分品种画像(富民系数与就业已由底座升级: 普查分部门城乡份额+λ校准,
    #    普查96大类就业结构; 见 satellite.urban_rural_shares / census_emp)
    prof = vc.commodity_profiles(layer)
    for r in prof:
        for k, v in list(r.items()):
            if isinstance(v, float):
                r[k] = round(v, 5)
    wcsv('commodity_chains.csv', prof)

    # 3. 消费端农户份额: v1整体加价率 + v2分品类加价率
    fsp, mrate = vc.farm_share_by_product(layer)
    for r in fsp:
        r['生产者价格口径'] = round(r['生产者价格口径'], 5)
        r['消费者价格口径(近似)'] = round(r['消费者价格口径(近似)'], 5)
    wcsv('farm_share_by_product.csv', fsp)
    print('整体流通加价率 %.3f' % mrate)
    fsp2, mk = vc.farm_share_v2(layer)
    for r in fsp2:
        for k in ('生产者价格口径', '加价率', '消费者价格口径'):
            r[k] = round(r[k], 5)
    wcsv('farm_share_by_product_v2.csv', fsp2)
    print('分品类加价率: 原始价格对', {k: round(v, 3) for k, v in mk['raw_pairs'].items()},
          'beta=%.3f' % mk['beta'])

    # 3c. v1.2主口径: SUT官方加价结构
    fsp3, om = vc.farm_share_v3(layer)
    for r in fsp3:
        for k in ('生产者价格口径', '加价率(官方结构×κ)', '消费者价格口径'):
            r[k] = round(r[k], 5)
    wcsv('farm_share_by_product_v3.csv', fsp3)
    print('SUT官方相对加价率', {k: round(v, 3) for k, v in om['rel'].items()},
          'κ=%.3f' % om['kappa'])

    # 3d. SAM4五等份富民系数
    try:
        qm = vc.quintile_multipliers()
        for r in qm:
            for k, v in list(r.items()):
                if isinstance(v, float):
                    r[k] = round(v, 5)
        wcsv('quintile_fumin.csv', qm)
    except Exception as e:
        print('五等份富民跳过:', e)

    # 3b. 宏微观对账
    rec = vc.reconciliation(layer)
    wcsv('reconciliation.csv', [{k: (round(v, 4) if isinstance(v, float) else v)
                                 for k, v in rec.items()}])
    print('对账:', {k: (round(v, 3) if isinstance(v, float) else v)
                    for k, v in rec.items() if k != '说明'})

    # 4. 组间对比
    gc = vc.group_compare(prof)
    for r in gc:
        for k, v in list(r.items()):
            if isinstance(v, float):
                r[k] = round(v, 5)
    wcsv('group_compare.csv', gc)

    # 5. AFS 账户摘要(直接复用 afs 模块)
    try:
        print(layer['afs'].report())
    except Exception as e:
        print('AFS报告跳过:', e)

    return {'fd': fd, 'fdn': fdn, 'prof': prof, 'fsp': fsp, 'mrate': mrate, 'gc': gc}


if __name__ == '__main__':
    main()
