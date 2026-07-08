# -*- coding: utf-8 -*-
"""fof — 资金流量表(非金融交易, 2022)与城乡收入来源构成(2023)解析。

数据(中国统计年鉴2024):
  3-15 资金流量表(非金融交易, 2022年, 亿元): 机构部门×交易项目, 运用/来源双列
  6-25/6-31 分地区城镇/农村居民人均可支配收入来源(2023): 取全国行四项构成

用途: SAM机构块的转移结构(2022结构, 按名义GDP比例缩放到2023);
      城乡财产/转移收入分配比例。
"""
import re
import xlrd

YB = '/root/data/数据/其他宏观数据/中国统计年鉴2024/中国统计年鉴2024（excel）'
GDP_SCALE = 126.06 / 120.47          # 2023/2022 名义GDP, 缩放FOF流量

# 3-15 列: (部门, 运用col, 来源col)
FOF_COLS = {'NFC': (1, 2), 'FIN': (3, 4), 'GOV': (5, 6), 'HH': (7, 8), 'ROW': (11, 12)}


def load_fof(path=f'{YB}/3-15 资金流量表(非金融交易，2022年).xls', scale=GDP_SCALE):
    """返回 {item: {sector: (运用, 来源)}}, 单位亿元(已缩放到2023)。"""
    s = xlrd.open_workbook(path).sheet_by_index(0)
    out = {}
    for r in range(5, s.nrows):
        lbl = re.sub(r'^[一二三四五六七八九十]+、|^\([一二三四五六]\)', '',
                     str(s.cell_value(r, 0)).strip())
        lbl = re.sub(r'\s+', '', lbl)
        if not lbl:
            continue
        rec = {}
        for sec, (cu, cs) in FOF_COLS.items():
            def num(c):
                v = s.cell_value(r, c)
                return float(v) * scale if isinstance(v, (int, float)) else 0.0
            rec[sec] = (num(cu), num(cs))
        # 同名行(如"其他")按出现顺序编号
        key = lbl
        k = 2
        while key in out:
            key = f'{lbl}{k}'
            k += 1
        out[key] = rec
    return out


def income_sources_2023():
    """城乡居民人均可支配收入四项构成(全国, 元): {'urban'/'rural': {...}}。"""
    files = {'urban': '6-25 分地区城镇居民人均可支配收入来源(2023年).xls',
             'rural': '6-31 分地区农村居民人均可支配收入来源(2023年).xls'}
    out = {}
    for k, fn in files.items():
        s = xlrd.open_workbook(f'{YB}/{fn}').sheet_by_index(0)
        # 找表头列: 工资性/经营净/财产净/转移净; 找"全 国"行
        hdr_row = None
        for r in range(min(8, s.nrows)):
            row = [re.sub(r'\s', '', str(s.cell_value(r, c))) for c in range(s.ncols)]
            if any('工资性' in x for x in row):
                hdr_row = r
                cols = {}
                for c, x in enumerate(row):
                    for key, pat in (('wage', '工资性'), ('operating', '经营净'),
                                     ('property', '财产净'), ('transfer', '转移净')):
                        if pat in x:
                            cols[key] = c
                break
        nat_row = None
        for r in range(hdr_row + 1, s.nrows):
            if re.sub(r'\s', '', str(s.cell_value(r, 0))) in ('全国', '全國'):
                nat_row = r
                break
        out[k] = {key: float(s.cell_value(nat_row, c)) for key, c in cols.items()}
    return out


if __name__ == '__main__':
    fof = load_fof()
    hh = {k: v['HH'] for k, v in fof.items() if v['HH'] != (0.0, 0.0)}
    print('住户部门主要流量(亿元, 2023缩放; 运用, 来源):')
    for k in ('劳动者报酬', '财产收入', '利息', '红利', '所得税、财产税', '社会保险缴款',
              '社会保险福利', '社会补助', '可支配总收入', '总储蓄'):
        for kk in (k, k + '等经常税'):
            if kk in fof:
                print(f'  {kk}: {fof[kk]["HH"][0]:.0f} / {fof[kk]["HH"][1]:.0f}')
                break
    print('\n政府部门:')
    for k in ('生产税净额', '所得税、财产税', '社会保险缴款', '社会保险福利', '社会补助', '总储蓄'):
        if k in fof:
            print(f'  {k}: {fof[k]["GOV"][0]:.0f} / {fof[k]["GOV"][1]:.0f}')
    inc = income_sources_2023()
    print('\n收入来源构成(元/人):', inc)
