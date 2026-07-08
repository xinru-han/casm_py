# -*- coding: utf-8 -*-
"""census_emp — 2020人口普查年鉴: 分行业大类(GB两位码)就业结构 + 城乡结构。

数据: 人口普查年鉴2020 表4-5(B0405全国, a=城市 b=镇 c=乡村), 长表10%抽样人数。
用法: 2020结构份额 × 2023官方三次产业就业总量(CME_Eplwage1.csv) 定标;
      城镇=城市+镇(常住口径, 与居民收入/消费口径一致)。
输出:
  emp_share_by_class(): {2位码: 全国就业份额}
  rural_share_by_class(): {2位码: 乡村就业占比}
"""
import re
import xlrd

ZK = '/root/data/数据/其他宏观数据/人口普查年鉴2020/zk/html'
CME = '/root/data/数据/其他宏观数据/就业基本情况/CME_Eplwage1.csv'

# GB/T 4754-2017 行业大类 名称→两位码 (普查表列名匹配用, 名称做空白归一)
GB_CLASS = {
    '农业': '01', '林业': '02', '畜牧业': '03', '渔业': '04',
    '农林牧渔专业及辅助性活动': '05',
    '煤炭开采和洗选业': '06', '石油和天然气开采业': '07', '黑色金属矿采选业': '08',
    '有色金属矿采选业': '09', '非金属矿采选业': '10', '开采专业及辅助性活动': '11',
    '其他采矿业': '12',
    '农副食品加工业': '13', '食品制造业': '14', '酒饮料和精制茶制造业': '15',
    '烟草制品业': '16', '纺织业': '17', '纺织服装服饰业': '18',
    '皮革毛皮羽毛及其制品和制鞋业': '19', '木材加工和木竹藤棕草制品业': '20',
    '家具制造业': '21', '造纸和纸制品业': '22', '印刷和记录媒介复制业': '23',
    '文教工美体育和娱乐用品制造业': '24', '石油煤炭及其他燃料加工业': '25',
    '化学原料和化学制品制造业': '26', '医药制造业': '27', '化学纤维制造业': '28',
    '橡胶和塑料制品业': '29', '非金属矿物制品业': '30',
    '黑色金属冶炼和压延加工业': '31', '有色金属冶炼和压延加工业': '32',
    '金属制品业': '33', '通用设备制造业': '34', '专用设备制造业': '35',
    '汽车制造业': '36', '铁路船舶航空航天和其他运输设备制造业': '37',
    '电气机械和器材制造业': '38', '计算机通信和其他电子设备制造业': '39',
    '仪器仪表制造业': '40', '其他制造业': '41', '废弃资源综合利用业': '42',
    '金属制品机械和设备修理业': '43',
    '电力热力生产和供应业': '44', '燃气生产和供应业': '45', '水的生产和供应业': '46',
    '房屋建筑业': '47', '土木工程建筑业': '48', '建筑安装业': '49',
    '建筑装饰装修和其他建筑业': '50',
    '批发业': '51', '零售业': '52',
    '铁路运输业': '53', '道路运输业': '54', '水上运输业': '55', '航空运输业': '56',
    '管道运输业': '57', '多式联运和运输代理业': '58', '装卸搬运和仓储业': '59',
    '邮政业': '60', '住宿业': '61', '餐饮业': '62',
    '电信广播电视和卫星传输服务': '63', '互联网和相关服务': '64',
    '软件和信息技术服务业': '65',
    '货币金融服务': '66', '资本市场服务': '67', '保险业': '68', '其他金融业': '69',
    '房地产业': '70', '租赁业': '71', '商务服务业': '72',
    '研究和试验发展': '73', '专业技术服务业': '74', '科技推广和应用服务业': '75',
    '水利管理业': '76', '生态保护和环境治理业': '77', '公共设施管理业': '78',
    '土地管理业': '79', '居民服务业': '80', '机动车电子产品和日用产品修理业': '81',
    '其他服务业': '82', '教育': '83', '卫生': '84', '社会工作': '85',
    '新闻和出版业': '86', '广播电视电影和录音制作业': '87', '文化艺术业': '88',
    '体育': '89', '娱乐业': '90',
    '中国共产党机关': '91', '国家机构': '92', '人民政协民主党派': '93',
    '社会保障': '94', '群众团体社会团体和其他成员组织': '95',
    '基层群众自治组织及其他组织': '96', '国际组织': '97',
}


def _norm(s):
    return re.sub(r'[\s、,，()（）]', '', str(s))


_GB_NORM = {_norm(k): v for k, v in GB_CLASS.items()}


def _read_total_row(path):
    """读一张B0405表: 返回 {2位码: 总计人数}。"""
    s = xlrd.open_workbook(path).sheet_by_index(0)
    # 表头: 行3=门类(合并), 行4=小计/大类; 总计行=第一个首列为'总 计'的行
    trow = None
    for r in range(s.nrows):
        if _norm(s.cell_value(r, 0)) in ('总计',):
            trow = r
            break
    assert trow is not None, path
    out = {}
    for c in range(1, s.ncols):
        h4 = _norm(s.cell_value(4, c))
        h3 = _norm(s.cell_value(3, c))
        name = h4 if h4 and h4 != '小计' else ''
        if not name and h3 and h3 != '合计':
            # 门类无大类细分(如国际组织), 行3名称直接使用
            name = h3
        code = _GB_NORM.get(name)
        if code is None:
            continue
        v = s.cell_value(trow, c)
        if isinstance(v, (int, float)) and v > 0:
            out[code] = out.get(code, 0.0) + float(v)
    return out


def load_census():
    """返回 (全国, 城市, 镇, 乡村) 各 {2位码: 人数(抽样)}。"""
    return (_read_total_row(f'{ZK}/B0405.xls'),
            _read_total_row(f'{ZK}/B0405a.xls'),
            _read_total_row(f'{ZK}/B0405b.xls'),
            _read_total_row(f'{ZK}/B0405c.xls'))


def official_totals_2023(path=CME):
    """CME csv: 2023官方就业(万人) {'total','primary','secondary','tertiary','urban','rural'}。"""
    import csv
    with open(path, encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            if row['Sgnyea'] == '2023':
                return {'total': float(row['Ee0101']), 'primary': float(row['Ee0102']),
                        'secondary': float(row['Ee0103']), 'tertiary': float(row['Ee0104']),
                        'urban': float(row['Ee0105']), 'rural': float(row['Ee0106'])}
    raise ValueError('2023 not found')


# 普查大类 → b01前缀 归并(IO表把这些大类并进邻近部门)
ALIAS_TO_B01 = {'12': '11', '92': '91', '93': '91', '96': '95', '97': '95'}


def _industry_of(code2):
    c = int(code2)
    if c <= 5:
        return 'primary'
    return 'secondary' if c <= 50 else 'tertiary'


def employment_2023_by_class():
    """2020普查大类结构 × 2023官方三次产业总量 → {2位码: 2023就业(万人)}。"""
    nat, *_ = load_census()
    tot = official_totals_2023()
    by_ind = {'primary': {}, 'secondary': {}, 'tertiary': {}}
    for code, v in nat.items():
        by_ind[_industry_of(code)][code] = v
    out = {}
    for ind, d in by_ind.items():
        ssum = sum(d.values())
        for code, v in d.items():
            b01 = ALIAS_TO_B01.get(code, code)
            out[b01] = out.get(b01, 0.0) + tot[ind] * v / ssum
    return out


def rural_share_by_class():
    """{2位码: 乡村常住就业占比(2020普查)}。城镇=城市+镇。"""
    nat, city, town, rural = load_census()
    u2, r2 = {}, {}
    for code in nat:
        b01 = ALIAS_TO_B01.get(code, code)
        u2[b01] = u2.get(b01, 0.0) + city.get(code, 0.0) + town.get(code, 0.0)
        r2[b01] = r2.get(b01, 0.0) + rural.get(code, 0.0)
    return {c: (r2[c] / (u2[c] + r2[c]) if u2[c] + r2[c] > 0 else 0.0) for c in u2}


if __name__ == '__main__':
    emp = employment_2023_by_class()
    rs = rural_share_by_class()
    print(f'覆盖大类数: {len(emp)}  合计: {sum(emp.values()):.0f}万人')
    top = sorted(emp.items(), key=lambda kv: -kv[1])[:10]
    for code, v in top:
        nm = [k for k, c in GB_CLASS.items() if c == code][0]
        print(f'  {code} {nm:<18} {v:8.0f}万人  乡村占比{rs.get(code, 0):.0%}')
    ags = {c: emp[c] for c in emp if int(c) <= 5}
    print(f'一产合计 {sum(ags.values()):.0f} (官方16882)  '
          f'农业乡村占比 {rs.get("01", 0):.0%}')
