# -*- coding: utf-8 -*-
"""satellite — 就业卫星账户 + 城乡劳动报酬拆分 + 城乡Type II。

就业(缺分行业官方数, 用标准近似, 可CSV覆盖):
  三次产业就业总量(2023, 统计年鉴2024, 内置近似) × 组内按劳动者报酬分摊到部门
  → e_i = 就业/总产出。细部门就业是估算值, 报告宜在门类/三次产业层聚合。
  覆盖接口: load_employment_csv('industry,emp_wan'两列, 行业门类级) 待用户提供。

城乡劳动报酬拆分(2023年鉴内置值校准, 可传参覆盖):
  农业部门劳动者报酬(含自雇混合收入) → 农村居民
  非农部门劳动者报酬 → 农村份额ρ=农村居民工资性收入总量/非农劳动报酬, 余归城镇
  内置: 城镇人均可支配51821元(工资性60.1%)×9.33亿人; 农村21691元(工资性42%)×4.77亿人

城乡Type II: 增广两户模型(农村/城镇各一行一列), 输出城乡收入诱发效应。
"""
import numpy as np

# ---- 2023 内置校准值(《中国统计年鉴2024》口径, 近似) ----
EMP_2023 = {'primary': 16881.0, 'secondary': 21546.0, 'tertiary': 35614.0}  # 万人
POP_URBAN, POP_RURAL = 93267.0, 47700.0            # 万人
INC_URBAN, INC_RURAL = 5.1821, 2.1691              # 人均可支配收入(万元)
WAGE_SHARE_URBAN, WAGE_SHARE_RURAL = 0.601, 0.420  # 工资性收入占比

SECONDARY_PREFIX = tuple(f'{i:02d}' for i in range(6, 51))
PRIMARY_PREFIX = ('01', '02', '03', '04', '05')


def industry_group(code):
    p = code[:2]
    if p in PRIMARY_PREFIX:
        return 'primary'
    if p in SECONDARY_PREFIX:
        return 'secondary'
    return 'tertiary'


def _groups(io):
    g = {'primary': [], 'secondary': [], 'tertiary': []}
    for i, c in enumerate(io.codes):
        # B层拆分部门代码形如 '01001_稻谷', 取前缀仍有效
        g[industry_group(c)].append(i)
    return g


def employment_coeffs(io, totals=EMP_2023):
    """e_i(万人/万元)。

    首选: 2020普查行业大类结构×2023官方三次产业总量(census_emp), 大类内按劳动报酬分摊
    ——96个大类, 远细于三次产业。普查数据不可用时回退到三次产业口径。
    """
    w = io.VA['VA001']
    e = np.zeros(io.n)
    try:
        from census_emp import employment_2023_by_class
        emp_cls = employment_2023_by_class()
        by_cls = {}
        for i, c in enumerate(io.codes):
            by_cls.setdefault(c[:2], []).append(i)
        for cls, idx in by_cls.items():
            tot = emp_cls.get(cls)
            if tot is None:                      # 普查缺该大类(如12其他采矿)→并入门类近邻
                continue
            wsum = w[idx].sum()
            base = wsum if wsum > 0 else len(idx)
            for i in idx:
                sh = (w[i] / wsum) if wsum > 0 else 1.0 / len(idx)
                e[i] = tot * sh / max(io.GO[i], 1e-9)
        if e.sum() > 0:
            return e
    except Exception:
        pass
    # 回退: 三次产业总量×组内劳动报酬结构
    for grp, idx in _groups(io).items():
        wsum = w[idx].sum()
        if wsum <= 0:
            continue
        for i in idx:
            e[i] = totals[grp] * (w[i] / wsum) / max(io.GO[i], 1e-9)
    return e


def urban_rural_shares(io, pop=(POP_URBAN, POP_RURAL), inc=(INC_URBAN, INC_RURAL),
                       wage_share=(WAGE_SHARE_URBAN, WAGE_SHARE_RURAL)):
    """(2,n) 矩阵: 各部门劳动者报酬中 [城镇, 农村] 居民份额。

    首选: 2020普查分行业大类城乡就业结构(常住口径, 假设部门内城乡同工资);
    回退: 农业全归农村 + 非农统一ρ(农村工资性收入总量校准)。
    """
    w = io.VA['VA001']
    S = np.zeros((2, io.n))                                     # 行0=城镇, 行1=农村
    try:
        from census_emp import rural_share_by_class
        rs = rural_share_by_class()
        fallback = np.mean(list(rs.values()))
        r_emp = np.array([rs.get(c[:2], fallback) for c in io.codes])  # 就业乡村占比
        # 结构来自普查, 水平校准到收入端: 农村劳动报酬目标 =
        #   农业劳动报酬(经营性, 按农业就业乡村占比) + 农村居民工资性收入总量
        ag = set(_groups(io)['primary'])
        nonag = np.array([i not in ag for i in range(io.n)])
        # 农业: 经营性报酬随常住地走, 直接用普查占比;
        # 非农: λ=农村相对工资系数, 校准到农村居民工资性收入总量(收入端水平)
        target = pop[1] * inc[1] * wage_share[1] * 1e4          # 万元
        lo, hi = 0.05, 1.5
        for _ in range(60):
            lam = (lo + hi) / 2
            sh_na = r_emp * lam / (1 - r_emp + r_emp * lam)
            tot = (w[nonag] * sh_na[nonag]).sum()
            lo, hi = (lam, hi) if tot < target else (lo, lam)
        sh = np.where(nonag, r_emp * lam / (1 - r_emp + r_emp * lam), r_emp)
        S[0], S[1] = 1.0 - sh, sh
        return S, {'source': 'census2020+income_calibrated', 'lambda_rural_wage': lam,
                   'rho_nonag_rural': float((S[1] * w).sum() / max(w.sum(), 1e-9))}
    except Exception:
        pass
    grp = _groups(io)
    ag = grp['primary']
    nonag = [i for i in range(io.n) if i not in set(ag)]
    rural_wage_total = pop[1] * inc[1] * wage_share[1] * 1e4    # 万元
    nonag_w = w[nonag].sum()
    rho = min(rural_wage_total / nonag_w, 0.9) if nonag_w > 0 else 0.0
    S[1, ag] = 1.0
    S[0, nonag] = 1.0 - rho
    S[1, nonag] = rho
    return S, {'source': 'rho_calibrated', 'rho_nonag_rural': rho}


def type2_urban_rural(eng, io):
    """两户增广模型: 返回城乡收入乘数与冲击评估函数。

    A2 = [[A, c_u, c_r], [w_u, 0, 0], [w_r, 0, 0]]
      c_u/c_r: 城镇/农村居民每1元收入的消费列(基年消费/居民收入)
      w_u/w_r: 各部门单位产出付给城镇/农村居民的劳动报酬
    """
    n = io.n
    S, info = urban_rural_shares(io)
    ti = np.where(io.GO > 0, io.GO, 1.0)
    w_u = S[0] * io.VA['VA001'] / ti
    w_r = S[1] * io.VA['VA001'] / ti
    # 居民收入总量: 用可支配收入总量(消费倾向=消费/收入<1, 余为储蓄漏出)
    y_u = POP_URBAN * INC_URBAN * 1e4
    y_r = POP_RURAL * INC_RURAL * 1e4
    c_u = io.F['FU102'] / y_u
    c_r = io.F['FU101'] / y_r
    A2 = np.zeros((n + 2, n + 2))
    A2[:n, :n] = eng.A
    A2[:n, n], A2[:n, n + 1] = c_u, c_r
    A2[n, :n], A2[n + 1, :n] = w_u, w_r
    L2 = np.linalg.inv(np.eye(n + 2) - A2)

    def impact(df):
        z = np.concatenate([np.asarray(df, float), [0.0, 0.0]])
        dx2 = L2 @ z
        return {'dX': dx2[:n], 'dVA': eng.v * dx2[:n],
                'dInc_urban': dx2[n], 'dInc_rural': dx2[n + 1],
                'dEmp': (eng.e * dx2[:n]) if eng.e is not None else None}

    return {'L2': L2, 'impact': impact, 'income_mult_urban': L2[n, :n],
            'income_mult_rural': L2[n + 1, :n], **info}


if __name__ == '__main__':
    from io_data import load_b01, domesticize
    from leontief import Engine
    io = domesticize(load_b01())
    eng = Engine(io)
    eng.e = employment_coeffs(io)
    emp = eng.e * io.GO
    grp = _groups(io)
    print('就业校验(万人):', {k: round(emp[v].sum(), 0) for k, v in grp.items()},
          '合计', round(emp.sum(), 0))
    S, info = urban_rural_shares(io)
    print(f'非农劳动报酬中农村居民份额 ρ = {info["rho_nonag_rural"]:.3f}')
    w_total = io.VA['VA001'].sum()
    print(f'劳动报酬城乡分配: 城镇 {(S[0]*io.VA["VA001"]).sum()/w_total:.1%} / '
          f'农村 {(S[1]*io.VA["VA001"]).sum()/w_total:.1%}')
    t2 = type2_urban_rural(eng, io)
    for s in ('谷物', '其他农产品', '屠宰及肉类加工品', '餐饮'):
        i = io.sectors.index(s)
        print(f'  {s}: 城镇收入乘数={t2["income_mult_urban"][i]:.3f} '
              f'农村收入乘数={t2["income_mult_rural"][i]:.3f}')
    # 就业乘数示例: 每亿元最终需求带动就业(人)
    dfv = np.zeros(io.n); i = io.sectors.index('谷物'); dfv[i] = 1e4  # 1亿元=1e4万元
    r = t2['impact'](dfv)
    print(f'谷物1亿元最终需求: ΔGDP={r["dVA"].sum()/1e4:.3f}亿元 '
          f'就业={r["dEmp"].sum()*1e4:.0f}人 '
          f'城乡收入={r["dInc_urban"]/1e4:.3f}/{r["dInc_rural"]/1e4:.3f}亿元')
