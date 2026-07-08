# -*- coding: utf-8 -*-
"""leontief — 乘数引擎: Leontief逆/Type I/Type II/价格模型/假设抽取。

均基于 IOTable(国产品口径优先, 避免进口漏损高估)。
  数量模型  ΔX = L·Δf,          L = (I−A)^{-1}
  价格模型  Δp = (I−A^T)^{-1}·Δv̄   (v̄=单位总投入的增加值/成本冲击)
  Type II   居民内生化: 增广A加一行(劳动报酬系数)一列(人均消费结构)
"""
import numpy as np
from io_data import IOTable


class Engine:
    def __init__(self, io: IOTable):
        self.io = io
        self.A = io.A
        n = io.n
        self.L = np.linalg.inv(np.eye(n) - self.A)          # Leontief 逆
        ti = np.where(io.GO > 0, io.GO, 1.0)
        self.v = io.VA['TVA'] / ti                          # 增加值率
        self.w = io.VA['VA001'] / ti                        # 劳动报酬率
        self.e = None                                       # 就业系数(satellite注入)

    # ---------- 数量模型 ----------
    def impact(self, df):
        """Δf → 各部门 ΔX, ΔVA, (ΔL 若有就业系数)。"""
        dx = self.L @ np.asarray(df, float)
        out = {'dX': dx, 'dVA': self.v * dx, 'dW': self.w * dx}
        if self.e is not None:
            out['dEmp'] = self.e * dx
        return out

    def multipliers(self):
        """Type I 产出/增加值/劳动报酬乘数(每1单位最终需求)。"""
        return {'output': self.L.sum(0),
                'va': self.v @ self.L,
                'wage': self.w @ self.L}

    # ---------- Type II (居民内生) ----------
    def type2(self, hh_consumption, hh_income_total=None):
        """增广闭合模型。
        hh_consumption: (n,) 居民消费列(国产品口径, 城乡合计或单列)
        hh_income_total: 居民总收入(标量, 默认=劳动报酬合计), 消费系数=消费/收入
        返回增广逆 L2 (n+1, n+1) 与 type II 乘数。
        """
        n = self.io.n
        hh_y = hh_income_total if hh_income_total is not None else self.io.VA['VA001'].sum()
        c = np.asarray(hh_consumption, float) / hh_y        # 收入→消费结构
        A2 = np.zeros((n + 1, n + 1))
        A2[:n, :n] = self.A
        A2[:n, n] = c
        A2[n, :n] = self.w
        L2 = np.linalg.inv(np.eye(n + 1) - A2)
        return {'L2': L2,
                'output': L2[:n, :n].sum(0),
                'va': self.v @ L2[:n, :n],
                'income': L2[n, :n]}         # 每1单位最终需求诱发的居民收入

    def impact_type2(self, df, hh_consumption, hh_income_total=None):
        t2 = self.type2(hh_consumption, hh_income_total)
        n = self.io.n
        df2 = np.concatenate([np.asarray(df, float), [0.0]])
        dx2 = t2['L2'] @ df2
        dx = dx2[:n]
        out = {'dX': dx, 'dVA': self.v * dx, 'dW': self.w * dx, 'dHHincome': dx2[n]}
        if self.e is not None:
            out['dEmp'] = self.e * dx
        return out

    # ---------- 价格模型 ----------
    def price_impact(self, dv_bar=None, dp_exog=None):
        """成本推动价格传导。
        dv_bar: (n,) 各部门单位成本外生变化(占总投入比例, 如增值税/工资冲击)
        dp_exog: {sector_idx: dp} 外生固定某些部门的价格变化(如化肥涨价10%→0.10),
                 其余部门价格内生。
        返回各部门价格相对变化 Δp。
        """
        n = self.io.n
        AT = self.A.T
        dv = np.zeros(n) if dv_bar is None else np.asarray(dv_bar, float)
        if dp_exog:
            exo = sorted(dp_exog)
            endo = [i for i in range(n) if i not in dp_exog]
            p = np.zeros(n)
            p[exo] = [dp_exog[i] for i in exo]
            # p_endo = A_ee^T p_endo + A_xe^T p_exo + dv_endo
            Aee = AT[np.ix_(endo, endo)]
            Axe = AT[np.ix_(endo, exo)]
            p[endo] = np.linalg.solve(np.eye(len(endo)) - Aee,
                                      Axe @ p[exo] + dv[endo])
            return p
        return np.linalg.solve(np.eye(n) - AT, dv)

    def cost_of_living(self, dp, budget_shares):
        """价格变化对生活成本的影响: Σ w_i·Δp_i (budget_shares按消费列算)。"""
        w = np.asarray(budget_shares, float)
        return float(w @ dp)

    # ---------- 假设抽取 ----------
    def hypothetical_extraction(self, idx):
        """抽取部门集合idx: 置其行列为0, 总产出损失度量系统重要性。"""
        A_ = self.A.copy()
        A_[idx, :] = 0.0
        A_[:, idx] = 0.0
        f = self.io.f_total.copy()
        f[idx] = 0.0
        x_ = np.linalg.solve(np.eye(self.io.n) - A_, f)
        x0 = self.L @ self.io.f_total
        return {'X_base': x0, 'X_extract': x_, 'loss': x0.sum() - x_.sum(),
                'loss_share': 1 - x_.sum() / x0.sum()}

    # ---------- 关联系数 ----------
    def linkages(self):
        """后向(列和/均值)与前向(Ghosh行和/均值)关联系数。"""
        ti = np.where(self.io.GO > 0, self.io.GO, 1.0)
        B = self.io.Z / ti[:, None]                          # 分配系数(Ghosh)
        G = np.linalg.inv(np.eye(self.io.n) - B)
        bl = self.L.sum(0) / self.L.sum(0).mean()
        fl = G.sum(1) / G.sum(1).mean()
        return {'backward': bl, 'forward': fl}


if __name__ == '__main__':
    from io_data import load_b01, load_b04, domesticize
    io = domesticize(load_b01())
    eng = Engine(io)
    m = eng.multipliers()
    # 恒等式1: 用基年最终需求还原总产出
    x_hat = eng.L @ io.f_total
    err = np.abs(x_hat - io.GO).max() / io.GO.max()
    print(f'L·f 还原总产出 相对误差 = {err:.2e}')
    # 恒等式2: 价格模型, dv̄=v(全部增加值作成本) → p=1
    p = eng.price_impact(dv_bar=eng.v + (io.Z_imp.sum(0) / np.where(io.GO > 0, io.GO, 1)))
    print(f'价格模型还原 p=1: 最大偏差 = {np.abs(p - 1).max():.2e}')
    ag = [i for i, c in enumerate(io.codes) if c[:2] in ('01', '02', '03', '04')]
    print(f'农业部门 Type I 产出乘数: ' +
          ', '.join(f'{io.sectors[i]}={m["output"][i]:.3f}' for i in ag[:6]))
    t2 = eng.type2(io.F['FU101'] + io.F['FU102'])
    print(f'谷物 TypeI={m["output"][0]:.3f}  TypeII={t2["output"][0]:.3f}  '
          f'诱发收入乘数={t2["income"][0]:.3f}')
    he = eng.hypothetical_extraction(ag)
    print(f'假设抽取农业: 总产出损失 {he["loss"]/1e8:.2f}万亿元 ({he["loss_share"]:.1%})')
