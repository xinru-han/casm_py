# -*- coding: utf-8 -*-
"""Macro-data readers for the 2024 household and agricultural-price yearbooks."""
import io as _io
import os
from pathlib import Path

import numpy as np
import pandas as pd

_DEFAULT_MACRO_DIR = Path(__file__).resolve().parents[3] / '数据' / '其他宏观数据'
MACRO_DIR = Path(os.environ.get(
    'CASM_MACRO_DATA_DIR', _DEFAULT_MACRO_DIR
)).expanduser().resolve()
HH_DIR = (MACRO_DIR / '中国住户调查年鉴2024' /
          '中国住户调查年鉴2024（excel）')
PRICE_31 = (MACRO_DIR / '中国农产品价格调查年鉴2024' /
            '中国农产品价格调查年鉴2024' /
            '3-1全国农产品集贸市场年度价格.xlsx')


def read_enc_xls(path):
    try:
        import msoffcrypto
    except ImportError as exc:
        raise RuntimeError(
            'msoffcrypto-tool is required to read the encrypted household yearbook'
        ) from exc
    with open(path, 'rb') as f:
        of = msoffcrypto.OfficeFile(f)
        of.load_key(password='VelvetSweatshop')
        buf = _io.BytesIO()
        of.decrypt(buf)
    return pd.read_excel(buf, header=None)


def _row_last_value(df, key):
    """Locate a first-column label and return its rightmost numeric value."""
    for i in range(len(df)):
        value = str(df.iloc[i, 0])
        if key in value.replace(' ', '').replace('　', ''):
            for j in range(df.shape[1] - 1, 0, -1):
                number = pd.to_numeric(df.iloc[i, j], errors='coerce')
                if np.isfinite(number):
                    return float(number)
    raise KeyError(key)


def hh_income_2023():
    out = {}
    for tag, filename in (
        ('urban', '1-2-2 城镇居民可支配收入及构成'),
        ('rural', '1-3-2 农村居民可支配收入及构成'),
    ):
        df = read_enc_xls(HH_DIR / f'{filename}.xls')
        income = _row_last_value(df, '可支配收入')
        wage = _row_last_value(df, '一、工资性收入')
        out[tag] = {'income': income, 'wage_share': wage / income}
    return out


def hh_food_exp_2023():
    out = {}
    for tag, filename in (
        ('all', '1-1-6 全国居民消费支出'),
        ('urban', '1-2-6 城镇居民消费支出'),
        ('rural', '1-3-6 农村居民消费支出'),
    ):
        df = read_enc_xls(HH_DIR / f'{filename}.xls')
        out[tag] = _row_last_value(df, '食品烟酒')
    return out


MARKET_ITEMS = {
    '蔬菜': ['大白菜', '黄瓜', '西红柿', '菜椒', '四季豆'],
    '水果': ['红富士苹果', '香蕉', '橙子'],
    '大豆': ['大豆'],
    '鸡蛋': ['鸡蛋'],
    '水产': ['草鱼', '鲤鱼', '鲢鱼'],
}


def market_prices_2023():
    df = pd.read_excel(PRICE_31, header=None)
    header = pd.to_numeric(df.iloc[2], errors='coerce').to_numpy(dtype=float)
    matches = np.flatnonzero(header == 2023)
    if matches.size == 0:
        raise ValueError(f'2023 column not found in market-price workbook: {PRICE_31}')
    column = int(matches[-1])
    prices = {}
    for i in range(3, len(df)):
        name = str(df.iloc[i, 0]).replace(' ', '').replace('　', '')
        value = pd.to_numeric(df.iloc[i, column], errors='coerce')
        if name and np.isfinite(value):
            prices[name] = float(value)
    out = {}
    for category, items in MARKET_ITEMS.items():
        values = [prices[x.replace(' ', '')] for x in items
                  if x.replace(' ', '') in prices]
        if values:
            out[category] = float(np.mean(values))
    return out
