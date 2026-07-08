# -*- coding: utf-8 -*-
"""io_data — 读取2023年投入产出表，构建A矩阵/增加值/最终使用，双尺度(211竞争型+42非竞争型)。

数据源(万元, 当年生产者价格):
  b01.xls  2023全国投入产出表 211产品部门 竞争型(进口列在最终使用之后)
  b04.xls  2023非竞争型投入产出表 42部门(国产品块+进口品块)

核心输出 IOTable:
  Z(n,n) 中间流量, F(n,k) 最终使用各列, GO(n) 总产出, VA块, IM(n) 进口
  A = Z / GO(列),  国产化: 竞争型表按进口比例剔除 → A_d
校验: 行平衡 GO = Z·1 + F·1 − IM;  列平衡 GO = 1·Z + TVA
"""
import numpy as np
import xlrd
from dataclasses import dataclass, field

DATA_DIR = '/root/data/数据/2023投入产出表'

# ---- b01 布局常量(已核实) ----
B01_ROW0, B01_N = 7, 211          # 部门行 7..217
B01_COL0 = 3                       # 部门列 3..213
B01_FU_CODES = ['FU101', 'FU102', 'THC', 'FU103', 'TC', 'FU201', 'FU202', 'GCF', 'EX', 'TFU']
B01_VA_ROWS = {'VA001': 219, 'VA002': 220, 'VA003': 221, 'VA004': 222, 'TVA': 223, 'TI': 224}
# ---- b04 布局常量(已核实) ----
B04_N = 42
B04_ROW_DOM, B04_ROW_IMP = 7, 49   # 国产品块 7..48, 进口品块 49..90
B04_COL0 = 4                       # 部门列 4..45
B04_FU = {'TC': 47, 'FU201': 48, 'FU202': 49, 'EX': 50, 'TFU': 51, 'IM': 52, 'GO': 53}
B04_VA_ROWS = {'VA001': 92, 'VA002': 93, 'VA003': 94, 'VA004': 95, 'TVA': 96, 'TI': 97}

FU_LABELS = {'FU101': '农村居民消费', 'FU102': '城镇居民消费', 'FU103': '政府消费',
             'FU201': '固定资本形成', 'FU202': '存货变动', 'EX': '出口'}
VA_LABELS = {'VA001': '劳动者报酬', 'VA002': '生产税净额', 'VA003': '固定资产折旧', 'VA004': '营业盈余'}


def _num(sheet, r, c):
    v = sheet.cell_value(r, c)
    if isinstance(v, (int, float)):
        return float(v)
    v = str(v).strip().replace(',', '')
    return float(v) if v not in ('', '-', '—') else 0.0


def _grid(sheet, r0, c0, nr, nc):
    return np.array([[_num(sheet, r0 + i, c0 + j) for j in range(nc)] for i in range(nr)])


@dataclass
class IOTable:
    """一张对齐后的IO表。单位: 万元。"""
    name: str
    sectors: list            # 部门中文名
    codes: list              # 部门代码
    Z: np.ndarray            # 中间流量 (n,n) — 国产化后为国产品流量
    F: dict                  # 最终使用列 {code: (n,)} — 国产化后为国产品最终使用
    GO: np.ndarray           # 总产出 (n,)
    VA: dict                 # 增加值行 {VA001..VA004, TVA: (n,)}
    IM: np.ndarray           # 进口 (n,)
    Z_imp: np.ndarray = None    # 进口品中间流量(非竞争型才有)
    F_imp: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)

    @property
    def n(self):
        return len(self.sectors)

    @property
    def A(self):
        """直接消耗系数(列系数); 总投入为0的部门系数置0。"""
        ti = np.where(self.GO > 0, self.GO, 1.0)
        return self.Z / ti[None, :]

    @property
    def va_rate(self):
        ti = np.where(self.GO > 0, self.GO, 1.0)
        return self.VA['TVA'] / ti

    @property
    def f_total(self):
        return sum(self.F[k] for k in self.F)

    def check(self, tol=1e-6):
        """行/列平衡相对误差; 竞争型行平衡含−IM。"""
        rows = self.Z.sum(1) + self.f_total - (0 if self.meta.get('noncompetitive') else self.IM)
        cols = self.Z.sum(0) + self.VA['TVA']
        if self.meta.get('noncompetitive') and self.Z_imp is not None:
            cols = cols + self.Z_imp.sum(0)  # 列平衡需加进口品中间投入
        scale = max(self.GO.max(), 1.0)
        err_r = np.abs(rows - self.GO).max() / scale
        err_c = np.abs(cols - self.GO).max() / scale
        return err_r, err_c


def load_b01(path=f'{DATA_DIR}/b01.xls'):
    """211部门竞争型表。"""
    s = xlrd.open_workbook(path).sheet_by_index(0)
    sectors, codes = [], []
    for i in range(B01_N):
        r = B01_ROW0 + i
        name = str(s.cell_value(r, 1)).strip() or str(s.cell_value(r, 0)).strip()
        sectors.append(name.replace('\n', ''))
        codes.append(str(s.cell_value(r, 2)).strip())
    Z = _grid(s, B01_ROW0, B01_COL0, B01_N, B01_N)
    # 最终使用列: TIU 在部门列之后(col 214), 其后依次 B01_FU_CODES, 再 IM, GO
    cfu0 = B01_COL0 + B01_N + 1
    F = {}
    for k, code in enumerate(B01_FU_CODES):
        col = np.array([_num(s, B01_ROW0 + i, cfu0 + k) for i in range(B01_N)])
        if code in FU_LABELS:
            F[code] = col
    IM = np.array([_num(s, B01_ROW0 + i, cfu0 + len(B01_FU_CODES)) for i in range(B01_N)])
    GO = np.array([_num(s, B01_ROW0 + i, cfu0 + len(B01_FU_CODES) + 1) for i in range(B01_N)])
    VA = {k: np.array([_num(s, r, B01_COL0 + j) for j in range(B01_N)])
          for k, r in B01_VA_ROWS.items() if k != 'TI'}
    VA['TVA'] = VA.pop('TVA') if 'TVA' in VA else VA['TVA']
    return IOTable('b01_211_competitive', sectors, codes, Z, F, GO, VA, IM)


def load_b04(path=f'{DATA_DIR}/b04.xls'):
    """42部门非竞争型表: 国产品块为主体, 进口品块单存。"""
    s = xlrd.open_workbook(path).sheet_by_index(0)
    sectors = [str(s.cell_value(B04_ROW_DOM + i, 2)).strip().replace('\n', '') for i in range(B04_N)]
    codes = [str(int(_num(s, B04_ROW_DOM + i, 3))) for i in range(B04_N)]
    Zd = _grid(s, B04_ROW_DOM, B04_COL0, B04_N, B04_N)
    Zm = _grid(s, B04_ROW_IMP, B04_COL0, B04_N, B04_N)

    def fu_col(row0, code):
        return np.array([_num(s, row0 + i, B04_FU[code]) for i in range(B04_N)])

    F = {k: fu_col(B04_ROW_DOM, k) for k in ('TC', 'FU201', 'FU202', 'EX')}
    F_imp = {k: fu_col(B04_ROW_IMP, k) for k in ('TC', 'FU201', 'FU202', 'EX')}
    GO = fu_col(B04_ROW_DOM, 'GO')
    IM = fu_col(B04_ROW_IMP, 'IM') if any(fu_col(B04_ROW_IMP, 'IM')) else fu_col(B04_ROW_DOM, 'IM')
    VA = {k: np.array([_num(s, r, B04_COL0 + j) for j in range(B04_N)])
          for k, r in B04_VA_ROWS.items() if k != 'TI'}
    return IOTable('b04_42_noncompetitive', sectors, codes, Zd, F, GO, VA, IM,
                   Z_imp=Zm, F_imp=F_imp, meta={'noncompetitive': True})


def domesticize(io: IOTable, import_alloc=None) -> IOTable:
    """竞争型→近似非竞争型: 各行按进口份额剔除, 默认比例法。

    比例法: μ_i = IM_i / (Z_i· + F_i(不含出口)); 出口假定全部国产。
    定向法(import_alloc): {row_i: [('Z', col_j, 进口值万元) | ('F', FU键, 值)]}
      指定行的进口优先定向到给定单元(以单元总用量为上限), 剩余按比例分摊——
      用于"进口大豆→压榨"这类进口高度集中于特定用途的商品行。
    """
    dom_use = io.Z.sum(1) + io.f_total - io.F['EX']
    with np.errstate(divide='ignore', invalid='ignore'):
        mu = np.where(dom_use > 0, io.IM / dom_use, 0.0)
    mu = np.clip(mu, 0.0, 1.0)
    Z_imp = io.Z * mu[:, None]
    Fm = {k: (np.zeros_like(v) if k == 'EX' else v * mu) for k, v in io.F.items()}

    for i, targets in (import_alloc or {}).items():
        zrow = np.zeros(io.n)
        frow = {k: 0.0 for k in io.F}
        # 1) 定向: 以单元总用量为上限
        for kind, key, val in targets:
            if kind == 'Z':
                cap = io.Z[i, key] - zrow[key]
                zrow[key] += min(max(val, 0.0), max(cap, 0.0))
            else:
                cap = io.F[key][i] - frow[key]
                frow[key] += min(max(val, 0.0), max(cap, 0.0))
        directed = zrow.sum() + sum(frow.values())
        if directed > io.IM[i] > 0:                      # 定向值超过进口总额→等比缩回
            sc = io.IM[i] / directed
            zrow *= sc
            frow = {k: v * sc for k, v in frow.items()}
            directed = io.IM[i]
        # 2) 剩余进口按剩余用量比例分摊(出口除外)
        rest_z = io.Z[i, :] - zrow
        rest_f = {k: (0.0 if k == 'EX' else io.F[k][i] - frow[k]) for k in io.F}
        rest_tot = rest_z.sum() + sum(rest_f.values())
        leftover = max(io.IM[i] - directed, 0.0)
        if rest_tot > 0 and leftover > 0:
            zrow += rest_z * (leftover / rest_tot)
            for k in frow:
                frow[k] += rest_f[k] * (leftover / rest_tot)
        Z_imp[i, :] = np.minimum(zrow, io.Z[i, :])
        for k in io.F:
            Fm[k][i] = min(frow[k], io.F[k][i]) if k != 'EX' else 0.0

    Zd = io.Z - Z_imp
    Fd = {k: io.F[k] - Fm[k] for k in io.F}
    out = IOTable(io.name + '_domestic', io.sectors, io.codes, Zd, Fd, io.GO, io.VA,
                  io.IM, Z_imp=Z_imp, F_imp=Fm,
                  meta={'noncompetitive': True, 'mu': mu, 'derived': True})
    return out


def aggregate(io: IOTable, mapping: dict, agg_names: list) -> IOTable:
    """按 mapping(部门idx→聚合idx) 聚合IO表, 用于211→42校准对比。"""
    m = len(agg_names)
    S = np.zeros((m, io.n))
    for i, g in mapping.items():
        S[g, i] = 1.0
    Z = S @ io.Z @ S.T
    F = {k: S @ v for k, v in io.F.items()}
    VA = {k: S @ v for k, v in io.VA.items()}
    out = IOTable(io.name + '_agg', agg_names, [str(i + 1) for i in range(m)],
                  Z, F, S @ io.GO, VA, S @ io.IM, meta=dict(io.meta))
    if io.Z_imp is not None:
        out.Z_imp = S @ io.Z_imp @ S.T
        out.F_imp = {k: S @ v for k, v in io.F_imp.items()}
    return out


if __name__ == '__main__':
    for loader in (load_b01, load_b04):
        io = loader()
        er, ec = io.check()
        print(f'{io.name}: n={io.n}  行平衡误差={er:.2e}  列平衡误差={ec:.2e}  '
              f'GO合计={io.GO.sum()/1e8:.2f}亿亿元? -> {io.GO.sum()/1e4/1e8:.2f}万亿元')
        if loader is load_b01:
            d = domesticize(io)
            erd, ecd = d.check()
            print(f'  国产化后: 行={erd:.2e} 列={ecd:.2e}  平均进口份额μ均值={d.meta["mu"].mean():.3f}')
