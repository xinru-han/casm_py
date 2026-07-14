# -*- coding: utf-8 -*-
"""Run the value-chain accounts and write output/*.csv."""
import argparse
import csv
import numbers
import os
import tempfile

import numpy as np

if __package__:
    from . import valuechain as vc
else:
    import valuechain as vc

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')
os.makedirs(OUT, exist_ok=True)


def wcsv(name, rows, fields=None):
    if not rows:
        return
    fields = fields or list(rows[0].keys())
    for row_no, row in enumerate(rows, start=1):
        for field in fields:
            value = row.get(field)
            if isinstance(value, numbers.Real) and not np.isfinite(value):
                raise ValueError(
                    f'{name} row {row_no} field {field} is non-finite: {value}'
                )
    target = os.path.join(OUT, name)
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            'w', dir=OUT, prefix=f'.{name}.', suffix='.tmp', delete=False,
            newline='', encoding='utf-8-sig'
        ) as handle:
            tmp_name = handle.name
            writer = csv.DictWriter(
                handle, fieldnames=fields, extrasaction='ignore',
                lineterminator='\n'
            )
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp_name, target)
    except Exception:
        if tmp_name and os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    print('->', name, len(rows), '行')


def main(allow_partial=False):
    layer = vc.load_layer()
    io = layer['io']
    print('B层部门数:', io.n)

    fd = vc.food_dollar(layer)
    fdn = vc.food_dollar(layer, narrow=True)
    rows = []
    for scope, data in (('宽口径(含酒饮茶)', fd), ('窄口径(不含酒饮茶)', fdn)):
        for tag in ('FAH', 'FAFH', 'ALL'):
            for stage, value in data[tag]['shares'].items():
                rows.append({
                    '口径': scope, '篮子': tag, '环节': stage,
                    '份额': round(value, 5),
                    '支出_万亿': round(data[tag]['E_万亿'], 3),
                })
    wcsv('food_dollar.csv', rows)

    profiles = vc.commodity_profiles(layer)
    for row in profiles:
        for key, value in list(row.items()):
            if isinstance(value, float):
                row[key] = round(value, 5)
    wcsv('commodity_chains.csv', profiles)

    shares, margin_rate = vc.farm_share_by_product(layer)
    for row in shares:
        row['生产者价格口径'] = round(row['生产者价格口径'], 5)
        row['消费者价格口径(近似)'] = round(row['消费者价格口径(近似)'], 5)
    wcsv('farm_share_by_product.csv', shares)
    print('整体流通加价率 %.3f' % margin_rate)

    shares2, market = vc.farm_share_v2(layer)
    for row in shares2:
        for key in ('生产者价格口径', '加价率', '消费者价格口径'):
            row[key] = round(row[key], 5)
    wcsv('farm_share_by_product_v2.csv', shares2)
    print('分品类加价率: 原始价格对',
          {k: round(v, 3) for k, v in market['raw_pairs'].items()},
          'beta=%.3f' % market['beta'])

    shares3, official = vc.farm_share_v3(layer)
    for row in shares3:
        for key in ('生产者价格口径', '加价率(官方结构×κ)', '消费者价格口径'):
            row[key] = round(row[key], 5)
    wcsv('farm_share_by_product_v3.csv', shares3)
    print('SUT官方相对加价率',
          {k: round(v, 3) for k, v in official['rel'].items()},
          'κ=%.3f' % official['kappa'])

    try:
        quintile = vc.quintile_multipliers()
        for row in quintile:
            for key, value in list(row.items()):
                if isinstance(value, float):
                    row[key] = round(value, 5)
        wcsv('quintile_fumin.csv', quintile)
    except Exception as exc:
        if not allow_partial:
            raise
        print('五等份富民跳过:', exc)

    reconciliation = vc.reconciliation(layer)
    wcsv('reconciliation.csv', [{
        key: round(value, 4) if isinstance(value, float) else value
        for key, value in reconciliation.items()
    }])
    print('对账:', {
        key: round(value, 3) if isinstance(value, float) else value
        for key, value in reconciliation.items() if key != '说明'
    })

    groups = vc.group_compare(profiles)
    for row in groups:
        for key, value in list(row.items()):
            if isinstance(value, float):
                row[key] = round(value, 5)
    wcsv('group_compare.csv', groups)

    try:
        print(layer['afs'].report())
    except Exception as exc:
        if not allow_partial:
            raise
        print('AFS报告跳过:', exc)

    return {
        'fd': fd, 'fdn': fdn, 'prof': profiles, 'fsp': shares,
        'mrate': margin_rate, 'gc': groups,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--allow-partial', action='store_true',
        help='write available outputs even if quintile or AFS diagnostics fail',
    )
    args = parser.parse_args()
    main(allow_partial=args.allow_partial)
