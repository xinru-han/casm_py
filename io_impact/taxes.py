# -*- coding: utf-8 -*-
"""taxes — v4税收账户: 分行业分税种(税务年鉴2024表1-3, 2023) + 关税/出口退税(财政年鉴)。

账户对应:
  stax  流转税(增值税+消费税, 分行业)   — 与b02产品税TP交叉校验
  dtax  所得税(企业→ENT承担, 个人→HH承担, 分行业)
  mtax  关税(财政年鉴总量2590.88亿, 按统计年鉴11-4进口商品结构分摊到产品)
  atax  其他生产税 = IO生产税净额 − 流转税口径差(残差, 含出口退税−17122亿)
"""
import re
import numpy as np
from xlscrypt import sheet_rows

TAX_F = ('/root/data/数据/其他宏观数据/中国税务年鉴2024/中国税务年鉴2024（EXCEL完美版）'
         '/1-3 全国税务部门组织税收收入分产业分税种情况（2023年）.xls')
TARIFF_2023 = 2590.88e4        # 万元(财政年鉴: 2590.88亿)
EXPORT_REBATE_2023 = -17121.92e4

# 税务年鉴行业名 → SUT 60活动名(空白归一后匹配; 大类→活动多为一对一)
def _norm(s):
    return re.sub(r'[\s、,，()（）·]|业$', '', str(s))


def load_tax_by_industry():
    """{行业名: {'vat','ctax','cit','pit','total'}} 万元, 明细行(数字编号行)。"""
    rows = sheet_rows(TAX_F)
    out = {}
    order = []
    for r in rows:
        lbl = str(r[0]).replace('\n', '').strip()
        m = re.match(r'^\d+\.(.+)$', lbl)
        sec = re.match(r'^（[一二三四五六七八九十]+）(.+)$', lbl)
        name = None
        if m:
            name = m.group(1)
        elif sec and sec.group(1) in ('公共管理、社会保障和社会组织', '其他行业',
                                      '农、林、牧、渔业'):
            name = sec.group(1)
        elif lbl == '一、第一产业':
            name = '农林牧渔业'
        if name is None:
            continue
        def num(x):
            if isinstance(x, (int, float)):
                return float(x)
            s = str(x).strip().replace(',', '')
            try:
                return float(s)
            except ValueError:
                return 0.0
        out[name] = {'total': num(r[1]), 'vat': num(r[2]), 'ctax': num(r[3]),
                     'cit': num(r[4]), 'pit': num(r[5])}
        order.append(name)
    return out


# 税务行业(GB大类) → SUT 60活动 显式映射
TAX_TO_ACT = {
    '煤炭开采和洗选业': 5, '石油和天然气开采业': 6, '黑色金属矿采选业': 7,
    '有色金属矿采选业': 7, '非金属矿采选业': 8, '开采专业及辅助性活动': 8, '其他采矿业': 8,
    '农副食品加工业': 9, '食品制造业': 10, '酒、饮料和精制茶制造业': 11, '烟草制品业': 11,
    '纺织业': 12, '纺织服装、服饰业': 12, '皮革、毛皮、羽毛及其制品和制鞋业': 12,
    '木材加工和木、竹、藤、棕、草制品业': 13, '家具制造业': 13,
    '造纸和纸制品业': 14, '印刷和记录媒介复制业': 14, '文教、工美、体育和娱乐用品制造业': 14,
    '石油、煤炭及其他燃料加工业': 15, '化学原料和化学制品制造业': 16, '医药制造业': 17,
    '化学纤维制造业': 18, '橡胶和塑料制品业': 18, '非金属矿物制品业': 19,
    '黑色金属冶炼和压延加工业': 20, '有色金属冶炼和压延加工业': 21, '金属制品业': 22,
    '通用设备制造业': 23, '专用设备制造业': 24, '汽车制造业': 25,
    '铁路、船舶、航空航天和其他运输设备制造业': 26, '电气机械和器材制造业': 27,
    '计算机、通信和其他电子设备制造业': 28, '仪器仪表制造业': 29,
    '其他制造业': 30, '废弃资源综合利用业': 30, '金属制品、机械和设备修理业': 30,
    '电力、热力生产和供应业': 31, '燃气生产和供应业': 32, '水的生产和供应业': 32,
    '房屋建筑业': 33, '土木工程建筑业': 34, '建筑安装业': 35,
    '建筑装饰、装修和其他建筑业': 36, '批发业': 37, '零售业': 38,
    '铁路运输业': 39, '道路运输业': 40, '水上运输业': 41, '航空运输业': 42,
    '管道运输业': 43, '多式联运和运输代理业': 43, '装卸搬运和仓储业': 43, '邮政业': 44,
    '住宿业': 45, '餐饮业': 45,
    '电信、广播电视和卫星传输服务': 46, '互联网和相关服务': 46, '软件和信息技术服务业': 46,
    '货币金融服务': 47, '其他金融业': 47, '资本市场服务': 48, '保险业': 49,
    '房地产开发经营': 50, '物业管理': 50, '房地产中介服务': 50, '房地产租赁经营': 50,
    '其他房地产业': 50, '租赁业': 51, '商务服务业': 51, '研究和试验发展': 52,
    '专业技术服务业': 53, '科技推广和应用服务业': 53,
    '水利管理业': 54, '生态保护和环境治理业': 54, '公共设施管理业': 54, '土地管理业': 54,
    '居民服务业': 55, '机动车、电子产品和日用产品修理业': 55, '其他服务业': 55,
    '学前教育': 56, '初等教育': 56, '中等教育': 56, '高等教育': 56, '特殊教育': 56,
    '技能培训、教育辅助及其他教育': 56, '卫生': 57, '社会工作': 57,
    '新闻和出版业': 58, '广播、电视、电影和录音制作业': 58, '文化艺术业': 58,
    '体育': 58, '娱乐业': 58, '公共管理、社会保障和社会组织': 59,
}


def map_to_activities(activities, sut=None):
    """W[k,j]=税行业k→活动j权重。农林牧渔按活动产出份额分摊0..4;
    '其他行业'按已匹配税收结构比例回摊(经税种rescale隐式处理)。"""
    tx = load_tax_by_industry()
    keys = list(tx)
    W = np.zeros((len(keys), len(activities)))
    ag_w = np.ones(5) / 5
    if sut is not None:
        ti = sut.VA['TI'][:5]
        ag_w = ti / ti.sum()
    unmatched = []
    for k, name in enumerate(keys):
        if name == '农林牧渔业':
            W[k, :5] = ag_w
            continue
        j = TAX_TO_ACT.get(name)
        if j is None:
            unmatched.append(name)
            continue
        W[k, j] = 1.0
    return tx, keys, W, unmatched


def taxes_by_activity(activities, sut=None):
    """{'vat','ctax','cit','pit'}: (nA,) 万元, 按行业匹配分摊。"""
    tx, keys, W, unmatched = map_to_activities(activities, sut)
    out = {}
    for t in ('vat', 'ctax', 'cit', 'pit'):
        v = np.array([tx[k][t] for k in keys])
        out[t] = v @ W
        # 未匹配行业的税按已匹配结构比例补齐(保总量)
        tot = v.sum()
        if out[t].sum() > 0:
            out[t] *= tot / out[t].sum()
    return out, unmatched


def tariff_by_product(products, IM):
    """关税按进口额结构分摊到70产品(近似: 农产品/工业品统一从量结构)。"""
    w = np.where(IM > 0, IM, 0.0)
    return TARIFF_2023 * w / w.sum()


if __name__ == '__main__':
    from sut import SUT
    t = SUT()
    out, unmatched = taxes_by_activity(t.activities, t)
    print('未匹配税行业:', unmatched)
    for k, v in out.items():
        print(f'{k}: 合计 {v.sum()/1e8:.2f}万亿')
    # 交叉校验: 增值税+消费税 vs b02产品税TP总量
    print(f'b02产品税TP合计: {t.TP.sum()/1e8:.2f}万亿 '
          f'(vat+ctax={ (out["vat"].sum()+out["ctax"].sum())/1e8:.2f}万亿, '
          f'差=出口退税等)')
    mt = tariff_by_product(t.products, t.IM)
    i = t.products.index('农产品')
    print(f'关税分摊: 合计{mt.sum()/1e8:.3f}万亿, 农产品{mt[i]/1e4:.0f}亿')
