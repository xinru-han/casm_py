# -*- coding: utf-8 -*-
"""macrodata — 其他宏观数据读取器(住户调查年鉴2024 / 农产品价格调查年鉴2024)。

用于三项静态升级:
  ① 城乡收入参数精确化(住户年鉴1-2-2/1-3-2, 替代satellite内置近似)
  ② 分品类流通加价率(价格年鉴3-1集贸价 × CASM农场价, 相对结构;
     总量校准到IO加价池)
  ③ 宏微观对账(住户年鉴1-x-7食品烟酒支出 vs IO食物篮子)
住户年鉴xls为加密OLE(默认密码VelvetSweatshop), 用msoffcrypto解密。
"""
import io as _io
import numpy as np
import pandas as pd
import msoffcrypto

HH_DIR = '/root/data/数据/其他宏观数据/中国住户调查年鉴2024/中国住户调查年鉴2024（excel）'
PRICE_31 = ('/root/data/数据/其他宏观数据/中国农产品价格调查年鉴2024/'
            '中国农产品价格调查年鉴2024/3-1全国农产品集贸市场年度价格.xlsx')


def read_enc_xls(path):
    with open(path, 'rb') as f:
        of = msoffcrypto.OfficeFile(f)
        of.load_key(password='VelvetSweatshop')   # Excel默认加密密码
        buf = _io.BytesIO()
        of.decrypt(buf)
    return pd.read_excel(buf, header=None)


def _row_last_value(df, key):
    """按首列关键词定位行, 取该行最右侧的有效数值(表尾可能有空列)。"""
    for i in range(len(df)):
        v = str(df.iloc[i, 0])
        if key in v.replace(' ', '').replace('　', ''):
            for j in range(df.shape[1] - 1, 0, -1):
                x = pd.to_numeric(df.iloc[i, j], errors='coerce')
                if np.isfinite(x):
                    return float(x)
    raise KeyError(key)


def hh_income_2023():
    """{'urban'|'rural': {'income': 人均可支配(元), 'wage_share': 工资性占比}} 2023年。"""
    out = {}
    for tag, f in (('urban', '1-2-2 城镇居民可支配收入及构成'),
                   ('rural', '1-3-2 农村居民可支配收入及构成')):
        df = read_enc_xls(f'{HH_DIR}/{f}.xls')
        inc = _row_last_value(df, '可支配收入')
        wage = _row_last_value(df, '一、工资性收入')
        out[tag] = {'income': inc, 'wage_share': wage / inc}
    return out


def hh_food_exp_2023():
    """{'urban'|'rural'|'all': 人均食品烟酒支出(元)} 2023年(住户调查口径, 含烟酒)。
    用1-x-6消费支出(绝对额)表, 1-x-7为构成(%)表。"""
    out = {}
    for tag, f in (('all', '1-1-6 全国居民消费支出'),
                   ('urban', '1-2-6 城镇居民消费支出'),
                   ('rural', '1-3-6 农村居民消费支出')):
        df = read_enc_xls(f'{HH_DIR}/{f}.xls')
        out[tag] = _row_last_value(df, '食品烟酒')
    return out


# ---- 集贸市场价格(2023, 元/kg) → 品类均价 ----
# 品类: 表内品种取简单平均(品种构成与IO品类不完全重合, 只用作相对结构)
MARKET_ITEMS = {
    '蔬菜': ['大白菜', '黄瓜', '西红柿', '菜椒', '四季豆'],
    '水果': ['红富士苹果', '香蕉', '橙子'],
    '大豆': ['大豆'],
    '鸡蛋': ['鸡蛋'],
    '水产': ['草鱼', '鲤鱼', '鲢鱼'],
}


def market_prices_2023():
    """{品类: 2023集贸市场均价(元/kg)}"""
    df = pd.read_excel(PRICE_31, header=None)
    hdr = df.iloc[2].tolist()
    col = max(i for i, v in enumerate(hdr) if isinstance(v, (int, float)) and v == 2023)
    name2p = {}
    for i in range(3, len(df)):
        nm = str(df.iloc[i, 0]).replace(' ', '').replace('　', '')
        v = df.iloc[i, col]
        if nm and isinstance(v, (int, float)) and np.isfinite(v):
            name2p[nm] = float(v)
    out = {}
    for cat, items in MARKET_ITEMS.items():
        ps = [name2p[x.replace(' ', '')] for x in items if x.replace(' ', '') in name2p]
        if ps:
            out[cat] = float(np.mean(ps))
    return out
