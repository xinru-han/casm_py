# -*- coding: utf-8 -*-
"""valuechain - 中国农业全产业链核算模块(基年2023, B层品种级 ~220部门)。

复用 CASM IO/SAM/卫星账户底座, 产出三块:
  1. 中国版 food dollar: 居民每1元食物消费沿链条的增加值分解
     (农业/农资/加工/包装/运输仓储/批发/零售/餐饮/能源/金融/其他 + 进口漏出),
     在家(FAH)与在外(FAFH)分列 — 对标 USDA marketing-bill 序列
  2. 分品种价值链画像: 稻/麦/玉米/豆/油/糖/薯/菜/果/畜/禽/水产等,
     前向去向(加工深度)、后向乘数(产出/增加值/就业)、
     富民系数(每1元最终需求诱发的农村居民收入, 城乡两户Type II)、
     前后向关联、平均传播链长(APL)
  3. 特色产业 vs 大宗粮食 对比记分板

口径: 2023年国产品IO表(进口按品种定向剔除), 生产者价格;
     居民消费的批发/零售/货运/仓储列 = 流通加价, 按食物在货物消费中的
     份额分摊到食物篮子(USDA margin-allocation 同理)。
     食物口径含酒/饮料/精制茶, 不含烟草(报告中亦给不含酒饮茶的窄口径)。
"""
import os
import pickle
import sys
from pathlib import Path

import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[1]
_IO_IMPACT = Path(os.environ.get(
    'CASM_IO_IMPACT_DIR', _REPO_ROOT.parent / 'io_impact'
)).expanduser().resolve()
if str(_IO_IMPACT) not in sys.path:
    sys.path.insert(0, str(_IO_IMPACT))

from impact import build_system
from bridge import Bridge

_LOCAL_PKL = _IO_IMPACT / 'output' / 'casm_runs.pkl'
_LEGACY_PKL = _REPO_ROOT.parent / 'io_impact' / 'output' / 'casm_runs.pkl'
PKL = Path(os.environ.get(
    'CASM_RUNS_PKL', _LOCAL_PKL if _LOCAL_PKL.exists() else _LEGACY_PKL
)).expanduser().resolve()


def _load_runs():
    """Load the trusted, locally generated CASM scenario pickle."""
    if not PKL.is_file():
        raise FileNotFoundError(
            f'CASM scenario pickle not found: {PKL}. Set CASM_RUNS_PKL or '
            'generate io_impact/output/casm_runs.pkl first.'
        )
    # Pickle can execute code while loading. Only load a trusted local file.
    with PKL.open('rb') as handle:
        runs = pickle.load(handle)
    if not isinstance(runs, dict) or not isinstance(runs.get('base'), dict):
        raise ValueError(f'invalid CASM scenario pickle structure: {PKL}')
    ricex = runs['base'].get('RICEX')
    if ricex is None or not hasattr(ricex, 'columns'):
        raise ValueError(f'base/RICEX missing from CASM scenario pickle: {PKL}')
    return runs


def _macrodata_module():
    if __package__:
        from . import macrodata
    else:
        import macrodata
    return macrodata


# ---------------------------------------------------------------- 构建B层系统
def load_layer():
    runs = _load_runs()
    first_year = min(int(c) for c in runs['base']['RICEX'].columns)
    base_struct = Bridge.scenario_from_sheets(runs['base'], first_year)
    # 拆分规格期望 SUGC/SUGB(糖料), CASM 基年表只有 SUGA(糖):
    # 以 SUGA 值为糖料拆分权重的近似(否则糖料权重为0, 被挤进残差)
    if 'SUGA' in base_struct and 'SUGC' not in base_struct:
        base_struct['SUGC'] = base_struct['SUGA']
    sys_ = build_system(casm_base=base_struct)
    return sys_['B']


# ---------------------------------------------------------------- 环节分组
# 按部门代码前缀 + 名称关键词把 ~220 个部门映射到价值链环节
STAGE_ORDER = ['农业生产', '农资投入', '食品加工', '包装材料', '运输仓储',
               '批发', '零售', '餐饮服务', '能源', '金融保险', '其他环节']

_FOOD_PROCESS_CODES = {
    '13017', '13019', '13020', '13021', '13022', '13023', '13024',
    '14025', '14026', '14027', '14028', '15029', '15030', '15031',
}  # 不含饲料13018和烟草16032
_AG_PROCESS_DEST_CODES = _FOOD_PROCESS_CODES | {'13018'}


def stage_of(code, name):
    c5 = code[:5]
    p2 = code[:2]
    if p2 in ('01', '02', '03', '04', '05'):
        return '农业生产'
    if ('肥料' in name or '农药' in name or '农' in name and '机械' in name
            or '兽用' in name or c5 == '13018'):
        return '农资投入'
    if c5 in _FOOD_PROCESS_CODES:
        return '食品加工'
    if ('纸' in name and '制品' in name) or '塑料' in name or '玻璃' in name \
            or '金属制品' in name and '容器' in name or '印刷' in name:
        return '包装材料'
    if p2 in ('53', '54', '55', '56', '57', '58', '59') or '仓储' in name:
        return '运输仓储'
    if code.startswith('51'):
        return '批发'
    if code.startswith('52'):
        return '零售'
    if '餐饮' in name or '住宿' in name:
        return '餐饮服务'
    if p2 in ('06', '07') or '电力' in name or '燃气' in name or '石油加工' in name:
        return '能源'
    if p2 in ('66', '67', '68') or '金融' in name or '保险' in name:
        return '金融保险'
    return '其他环节'


# 食物商品部门(最终产品口径): 农业食用 + 食品加工(含酒饮茶)
_FARM_NONFOOD_KW = ('棉', '林产品', '农、林、牧、渔服务', '其他种植')


def food_final_sectors(io, narrow=False):
    """返回(食物商品部门idx, 其中农业鲜活idx)。narrow=True 剔除酒/饮料/茶。"""
    idx, fresh = [], []
    for i, (c, s) in enumerate(zip(io.codes, io.sectors)):
        if c[:2] in ('01', '02', '03', '04'):
            if any(k in s for k in _FARM_NONFOOD_KW):
                continue
            idx.append(i); fresh.append(i)
        elif c[:5] in _FOOD_PROCESS_CODES:
            if narrow and c[:5] in ('15029', '15030', '15031'):
                continue
            idx.append(i)
    return idx, fresh


# ---------------------------------------------------------------- food dollar
def margin_alloc_share(io, food_idx):
    """食物在居民货物消费中的份额 → 用于分摊批发/零售/货运/仓储加价。"""
    hh = io.F['FU101'] + io.F['FU102']
    goods = [i for i, c in enumerate(io.codes) if c[:2] <= '43']   # 农业+采矿+制造+水电气
    food_hh = hh[np.array(food_idx)].sum()
    goods_hh = hh[np.array(goods)].sum()
    if not np.isfinite(food_hh) or food_hh <= 0:
        raise ValueError(f'food household consumption must be positive and finite, got {food_hh}')
    if not np.isfinite(goods_hh) or goods_hh <= 0:
        raise ValueError(f'goods household consumption must be positive and finite, got {goods_hh}')
    return float(food_hh / goods_hh)


def _margin_sectors(io):
    out = []
    for i, (c, s) in enumerate(zip(io.codes, io.sectors)):
        if c.startswith('51') or c.startswith('52'):
            out.append(i)
        elif ('货物运输' in s or '仓储' in s or '多式联运' in s or '管道运输' in s):
            out.append(i)
    return out


def food_basket(io, narrow=False):
    """居民食物消费向量(国产品生产者价格+分摊加价), 与 FAFH(餐饮)向量。"""
    hh = io.F['FU101'] + io.F['FU102']
    fidx, _ = food_final_sectors(io, narrow)
    f_fah = np.zeros(io.n)
    f_fah[np.array(fidx)] = hh[np.array(fidx)]
    share = margin_alloc_share(io, fidx)
    for i in _margin_sectors(io):
        f_fah[i] += hh[i] * share
    f_fafh = np.zeros(io.n)
    for i, s in enumerate(io.sectors):
        if '餐饮' in s:
            f_fafh[i] = hh[i]
    return f_fah, f_fafh, share


def food_dollar(layer, narrow=False):
    """返回 {basket: {stage: 份额}, ...}; 份额相对居民名义支出, 余项=进口等漏出。"""
    io, eng = layer['io'], layer['eng']
    f_fah, f_fafh, mshare = food_basket(io, narrow)
    stages = [stage_of(c, s) for c, s in zip(io.codes, io.sectors)]
    res = {'_margin_share': mshare}
    for tag, f in (('FAH', f_fah), ('FAFH', f_fafh), ('ALL', f_fah + f_fafh)):
        E = f.sum()
        if not np.isfinite(E) or E <= 0 or not np.all(np.isfinite(f)):
            raise ValueError(f'{tag} food expenditure must be positive and finite, got {E}')
        w = eng.v * (eng.L @ f)          # 各部门被诱发的增加值
        if not np.all(np.isfinite(w)):
            raise FloatingPointError(f'{tag} value-added attribution contains non-finite values')
        d = {st: 0.0 for st in STAGE_ORDER}
        for i, st in enumerate(stages):
            d[st] += w[i]
        shares = {st: val / E for st, val in d.items()}
        shares['进口及税费漏出'] = 1.0 - w.sum() / E
        res[tag] = {'E_万亿': E / 1e8, 'shares': shares}
    return res


# ---------------------------------------------------------------- 品种画像
# B层农业部门 → 展示名(顺序即报告顺序)
def farm_sectors(io):
    out = []
    for i, (c, s) in enumerate(zip(io.codes, io.sectors)):
        if c[:2] in ('01', '02', '03', '04'):
            out.append((i, s))
    return out


def apl_forward(io):
    """Ghosh 平均传播链长: 农业部门产出到达最终使用的平均步数。"""
    ti = np.where(io.GO > 0, io.GO, 1.0)
    B = io.Z / ti[:, None]                 # 分配系数(行)
    eye = np.eye(io.n)
    G = np.linalg.solve(eye - B, eye)      # Ghosh 逆
    H = G @ (G - np.eye(io.n))
    # 部门i的前向APL: 加权平均 (权=G_ij-δ), APL_ij = H_ij/(G_ij-δ)
    D = G - np.eye(io.n)
    with np.errstate(divide='ignore', invalid='ignore'):
        apl = np.where(D.sum(1) > 1e-12, H.sum(1) / np.maximum(D.sum(1), 1e-12), 0.0)
    return apl


def forward_use(io, i):
    """部门i产出去向份额: 加工中间投入 / 其他中间 / 居民消费 / 出口 / 其他最终。"""
    row_z = io.Z[i]
    to_proc = sum(
        row_z[j] for j in range(io.n)
        if io.codes[j][:5] in _AG_PROCESS_DEST_CODES or '餐饮' in io.sectors[j]
    )
    to_feed = sum(
        row_z[j] for j in range(io.n)
        if io.codes[j][:5] == '13018' or '饲料' in io.sectors[j]
    )
    to_other_mid = row_z.sum() - to_proc
    hh = io.F['FU101'][i] + io.F['FU102'][i]
    ex = io.F['EX'][i]
    tot = row_z.sum() + sum(io.F[k][i] for k in io.F)
    tot = max(tot, 1e-9)
    return {'加工去向': to_proc / tot, '其中饲料': to_feed / tot,
            '其他中间': to_other_mid / tot, '居民直接消费': hh / tot,
            '出口': ex / tot,
            '其他最终使用': 1 - (to_proc + to_other_mid + hh + ex) / tot}


def commodity_profiles(layer):
    io, eng, t2 = layer['io'], layer['eng'], layer['t2']
    mult = eng.multipliers()
    link = eng.linkages()
    apl = apl_forward(io)
    inc_r, inc_u = t2['income_mult_rural'], t2['income_mult_urban']
    emp = eng.L.T @ eng.e if eng.e is not None else np.zeros(io.n)  # 就业乘数(万人/万元)
    rows = []
    for i, name in farm_sectors(io):
        fu = forward_use(io, i)
        rows.append({
            '部门': name, 'idx': i,
            '产出_亿元': io.GO[i] / 1e4,
            '产出乘数': mult['output'][i],
            '增加值乘数': mult['va'][i],
            '富民系数_农村收入/元': inc_r[i],
            '城镇收入/元': inc_u[i],
            '就业系数_人/万元': emp[i] * 1e4,   # 万人/万元→人/万元
            '后向关联': link['backward'][i] if 'backward' in link else np.nan,
            '前向关联': link['forward'][i] if 'forward' in link else np.nan,
            '前向链长APL': apl[i],
            '加工去向份额': fu['加工去向'], '饲料去向份额': fu['其中饲料'],
            '居民直接消费份额': fu['居民直接消费'], '出口份额': fu['出口'],
        })
    return rows


# 消费端农户份额: 每1元食物最终产品支出中体现的农业增加值
def farm_share_by_product(layer):
    io, eng = layer['io'], layer['eng']
    stages = [stage_of(c, s) for c, s in zip(io.codes, io.sectors)]
    farm_idx = [i for i, st in enumerate(stages) if st == '农业生产']
    vfarm = np.zeros(io.n)
    vfarm[farm_idx] = eng.v[farm_idx]
    fs = vfarm @ eng.L                        # 每1元最终需求中的农业增加值(生产者价格)
    fidx, fresh = food_final_sectors(io)
    # 鲜活品到消费端需除以(1+加价率): 用整体食物篮子的加价率近似
    f_fah, _, _ = food_basket(io)
    m_idx = _margin_sectors(io)
    pool = float(f_fah[m_idx].sum())
    farm_food = float(f_fah[np.array(fidx)].sum())
    if not np.isfinite(pool) or pool < 0:
        raise ValueError(f'food margin pool must be finite and non-negative, got {pool}')
    if not np.isfinite(farm_food) or farm_food <= 0:
        raise ValueError(f'food commodity consumption must be positive and finite, got {farm_food}')
    margin_rate = pool / farm_food
    out = []
    for j in fidx:
        raw = fs[j]
        consumer = raw / (1 + margin_rate)
        out.append({'产品': io.sectors[j], '生产者价格口径': raw,
                    '消费者价格口径(近似)': consumer,
                    '是否鲜活': j in fresh})
    return out, margin_rate


# ---------------------------------------------------------------- 升级①: 分品类加价率(价格年鉴3-1)
def margin_by_category(layer):
    """鲜活品类加价率: 集贸价/CASM农场价提供市场购买情境。

    有价格对的品类保留原始市场价/农场价加价率，其他品类使用IO平均率。
    beta仅是稀释诊断，不乘回品类加价率。"""
    macrodata = _macrodata_module()
    io = layer['io']
    mkt = macrodata.market_prices_2023()
    farm_p = _casm_farm_prices()
    pairs = {}     # 品类 → 原始加价率
    for cat, fp_key in (('蔬菜', 'VEGT'), ('水果', 'FRTO'), ('大豆', 'SOYS')):
        if cat in mkt and fp_key in farm_p and farm_p[fp_key] > 0:
            pairs[cat] = mkt[cat] / farm_p[fp_key] - 1.0
    # IO加价池与食物商品消费
    fidx, fresh = food_final_sectors(io)
    f_fah, _, _ = food_basket(io)
    pool = f_fah[_margin_sectors(io)].sum()
    cons = {io.sectors[j]: f_fah[j] for j in fidx}
    consumption = float(sum(cons.values()))
    if not np.isfinite(pool) or pool < 0:
        raise ValueError(f'food margin pool must be finite and non-negative, got {pool}')
    if not np.isfinite(consumption) or consumption <= 0:
        raise ValueError(f'food commodity consumption must be positive and finite, got {consumption}')
    m_bar = pool / consumption
    # 双口径并存(不强行拉平): 价格对加价率是"市场购买"口径,
    # IO均值m_bar是"全消费含自产自用(零加价)"口径, 两者量级差异本身有信息——
    # 隐含的自给稀释度 beta = 若全按价格对结构则超出IO池的倍数
    raw = {s: pairs.get(s, m_bar) for s in cons}
    implied_pool = float(sum(raw[s] * cons[s] for s in cons))
    if not np.isfinite(implied_pool) or implied_pool <= 0:
        raise ValueError(f'implied market-purchase margin pool must be positive and finite, got {implied_pool}')
    beta = pool / implied_pool
    m_k = {s: pairs.get(s, m_bar) for s in cons}     # 有价格对→购买口径, 其余→IO均值
    return {'m_k': m_k, 'beta': float(beta), 'm_bar': float(m_bar),
            'raw_pairs': pairs, 'pool_万亿': pool / 1e8}


def _casm_farm_prices():
    runs = _load_runs()
    fy = min(int(c) for c in runs['base']['RICEX'].columns)
    b = Bridge.scenario_from_sheets(runs['base'], fy)
    return {c: b[c].get('P', 0.0) for c in b}


def farm_share_v2(layer):
    """消费端农户份额v2: 有价格对的鲜活品类用市场购买口径加价率(蔬菜/水果/大豆),
    其余沿用IO整体均值(含自产自用)。两口径含义见 margin_by_category 注释。"""
    io, eng = layer['io'], layer['eng']
    mk = margin_by_category(layer)
    stages = [stage_of(c, s) for c, s in zip(io.codes, io.sectors)]
    farm_idx = [i for i, st in enumerate(stages) if st == '农业生产']
    vfarm = np.zeros(io.n)
    vfarm[farm_idx] = eng.v[farm_idx]
    fs = vfarm @ eng.L
    fidx, fresh = food_final_sectors(io)
    out = []
    for j in fidx:
        m = mk['m_k'].get(io.sectors[j], mk['m_bar'])
        out.append({'产品': io.sectors[j], '生产者价格口径': fs[j],
                    '加价率': m, '消费者价格口径': fs[j] / (1 + m),
                    '是否鲜活': j in fresh,
                    '有价格对': io.sectors[j] in mk['raw_pairs']})
    return out, mk


# ---------------------------------------------------------------- 升级③: SUT官方加价结构(v1.2)
# 食物最终产品 → SUT 70产品组(官方margins/产品税所在层)
_SUT_GROUP = {'种植': 0, '林': 1, '畜牧': 2, '渔': 3, '初加工': 10, '食品制造': 11, '酒饮茶': 12}


def _sut_group_of(code, name):
    p2, c5 = code[:2], code[:5]
    if p2 == '01':
        return '种植'
    if p2 == '02':
        return '林'
    if p2 == '03':
        return '畜牧'
    if p2 == '04':
        return '渔'
    if c5 in ('13017', '13019', '13020', '13021', '13022', '13023', '13024'):
        return '初加工'
    if c5 in ('14025', '14026', '14027', '14028'):
        return '食品制造'
    if c5 in ('15029', '15030', '15031'):
        return '酒饮茶'
    return None


def official_margins(layer):
    """SUT官方产品级加价结构 × 居民篮子池总量 → 分组加价率(v1.2主口径)。

    m_g = κ × r_mg_g/(1−r_mg_g−r_tp_g)  (官方购买者价份额→基本价markup),
    κ 使 Σ_j m_{g(j)}·消费_j = 居民食物加价池(与IO一致)。
    官方r_mg是全用途平均(比例法), 居民零售加价高于均值 → κ>1 属预期。"""
    from sut import SUT
    io = layer['io']
    s = SUT()
    rel = {}
    for g, gi in _SUT_GROUP.items():
        denom = float(1.0 - s.r_mg[gi] - s.r_tp[gi])
        if not np.isfinite(denom) or denom <= 0:
            raise ValueError(f'invalid SUT basic-price denominator for {g}: {denom}')
        rel[g] = float(s.r_mg[gi] / denom)
        if not np.isfinite(rel[g]) or rel[g] < 0:
            raise ValueError(f'invalid SUT relative margin for {g}: {rel[g]}')
    fidx, fresh = food_final_sectors(io)
    f_fah, _, _ = food_basket(io)
    pool = f_fah[_margin_sectors(io)].sum()
    cons_rel = 0.0
    grp_of = {}
    for j in fidx:
        g = _sut_group_of(io.codes[j], io.sectors[j])
        if g not in rel:
            raise ValueError(f'food sector has no SUT margin group: {io.codes[j]} {io.sectors[j]}')
        grp_of[j] = g
        cons_rel += rel[g] * f_fah[j]
    if not np.isfinite(pool) or pool < 0:
        raise ValueError(f'food margin pool must be finite and non-negative, got {pool}')
    if not np.isfinite(cons_rel) or cons_rel <= 0:
        raise ValueError(f'SUT-weighted food consumption must be positive and finite, got {cons_rel}')
    kappa = pool / cons_rel
    m_j = {j: kappa * rel[grp_of[j]] for j in fidx}
    return {'m_j': m_j, 'kappa': float(kappa), 'rel': rel,
            'r_tp': {g: float(s.r_tp[gi]) for g, gi in _SUT_GROUP.items()}}


def farm_share_v3(layer):
    """消费端农户份额v1.2主口径: SUT官方分组加价结构(κ校准到居民池)。"""
    io, eng = layer['io'], layer['eng']
    om = official_margins(layer)
    stages = [stage_of(c, s) for c, s in zip(io.codes, io.sectors)]
    farm_idx = [i for i, st in enumerate(stages) if st == '农业生产']
    vfarm = np.zeros(io.n)
    vfarm[farm_idx] = eng.v[farm_idx]
    fs = vfarm @ eng.L
    fidx, fresh = food_final_sectors(io)
    out = []
    for j in fidx:
        m = om['m_j'][j]
        out.append({'产品': io.sectors[j], 'SUT组': _sut_group_of(io.codes[j], io.sectors[j]),
                    '生产者价格口径': fs[j], '加价率(官方结构×κ)': m,
                    '消费者价格口径': fs[j] / (1 + m), '是否鲜活': j in fresh})
    return out, om


# ---------------------------------------------------------------- 升级④: SAM4五等份富民
def quintile_multipliers():
    """SAM4(IFPRI式, 品种拆分)乘数: 每1元农业商品最终需求诱发的城乡×五等份收入。

    注入活动账户(a-品种, 国内生产需求, 不含进口漏出; c-商品账户会把进口漏出
    计入, 大豆等高进口品种会失真)。SUGA→SUGC别名与load_layer一致。
    返回行=品种活动账户, 列=hhd-u1..5, hhd-r1..5, 及农村合计/低40%占比。"""
    from sam4 import build_sam4
    from sam4_agsplit import split_sam4, land_intensity
    from costdata import build_cost_shares
    S0, ACC0, t, hh = build_sam4()
    runs = _load_runs()
    fy = min(int(c) for c in runs['base']['RICEX'].columns)
    base_struct = Bridge.scenario_from_sheets(runs['base'], fy)
    if 'SUGA' in base_struct and 'SUGC' not in base_struct:
        base_struct['SUGC'] = base_struct['SUGA']
    S2, ACC = split_sam4(S0, ACC0, t, base_struct, cost_shares=build_cost_shares(),
                         land_int=land_intensity())
    endo = [i for i, x in enumerate(ACC)
            if x.startswith(('a-', 'c-', 'hhd')) or x in
            ('trc', 'flab-l', 'flab-m', 'flab-h', 'flnd', 'fcap', 'ent')]
    tot = S2.sum(0)[endo]
    tot = np.where(tot > 0, tot, 1.0)
    eye = np.eye(len(endo))
    M = np.linalg.solve(eye - S2[np.ix_(endo, endo)] / tot[None, :], eye)
    ACC = list(np.array(ACC)[endo])
    hh_u = [ACC.index(f'hhd-u{k}') for k in range(1, 6)]
    hh_r = [ACC.index(f'hhd-r{k}') for k in range(1, 6)]
    rows = []
    for a in ACC:
        if not a.startswith('a-'):
            continue
        name = a[2:]
        if not any(k in name for k in ('稻', '小麦', '玉米', '大豆', '油料', '棉花',
                                       '糖料', '薯', '蔬菜', '水果', '林',
                                       '畜牧', '渔')):
            continue
        j = ACC.index(a)
        u = [float(M[i, j]) for i in hh_u]
        r = [float(M[i, j]) for i in hh_r]
        rows.append({'商品': name,
                     **{f'城镇Q{k+1}': u[k] for k in range(5)},
                     **{f'农村Q{k+1}': r[k] for k in range(5)},
                     '农村合计': sum(r), '城镇合计': sum(u),
                     '农村低40%占农村': (r[0] + r[1]) / max(sum(r), 1e-9)})
    return rows


# ---------------------------------------------------------------- 升级②: 宏微观对账(住户调查年鉴)
def reconciliation(layer):
    """IO食物篮子 vs 住户调查食品烟酒支出的对账表。"""
    macrodata = _macrodata_module()
    from satellite import POP_URBAN, POP_RURAL
    io = layer['io']
    f_fah, f_fafh, _ = food_basket(io)                    # 宽口径(含酒饮茶,不含烟)
    exp = macrodata.hh_food_exp_2023()                    # 人均, 含烟酒
    if any(not np.isfinite(exp[k]) or exp[k] <= 0 for k in ('urban', 'rural')):
        raise ValueError(f'household food expenditure must be positive and finite: {exp}')
    hh_total = (POP_URBAN * exp['urban'] + POP_RURAL * exp['rural']) / 1e8  # 万亿
    io_total = (f_fah.sum() + f_fafh.sum()) / 1e8
    # 烟草: IO居民烟草消费(生产者价格+比例加价)近似住户口径的烟支出
    tob = [i for i, s in enumerate(io.sectors) if '烟草' in s]
    hh = io.F['FU101'] + io.F['FU102']
    tob_v = float(hh[tob].sum()) / 1e8
    return {'住户调查_食品烟酒_万亿': hh_total,
            'IO口径_食物篮子(不含烟)_万亿': io_total,
            'IO口径_烟草消费(生产者价)_万亿': tob_v,
            'IO/住户比值(加回烟草)': (io_total + tob_v) / hh_total,
            '说明': 'IO口径含自产自用虚拟价值与FISIM等核算调整, 系统性高于住户调查口径'}


# ---------------------------------------------------------------- 组间对比
GROUPS = {
    '大宗粮食': ('稻谷', '小麦', '玉米', '其他谷物'),
    '特色种植(菜果糖薯)': ('蔬菜', '水果', '糖料', '薯类'),
    '油料大豆': ('大豆', '油料'),
    '畜禽': ('家禽', '牲畜'),
    '水产': ('水产养殖', '水产捕捞'),
}


def group_compare(profiles):
    res = []
    for g, kws in GROUPS.items():
        rows = [r for r in profiles if any(k in r['部门'] for k in kws)]
        if not rows:
            continue
        w = np.array([r['产出_亿元'] for r in rows])
        if not np.all(np.isfinite(w)) or w.sum() <= 0:
            raise ValueError(f'group output weights must be positive and finite for {g}')
        w = w / w.sum()
        agg = {'组': g, '产出_亿元': sum(r['产出_亿元'] for r in rows)}
        for k in ('产出乘数', '增加值乘数', '富民系数_农村收入/元', '就业系数_人/万元',
                  '前向链长APL', '加工去向份额', '居民直接消费份额'):
            agg[k] = float(np.dot(w, [r[k] for r in rows]))
        res.append(agg)
    return res
