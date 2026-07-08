"""Inter-provincial transport costs → provincial price wedges.

A first-order spatial-price layer for the regional CASM: instead of one
national price, each province faces a *local* price that differs from the
national hub by the freight cost of moving the commodity between the province
and the national market, with the sign set by the province's structural trade
position:

    local_price(c, p) = hub_price(c) + sign · freight(c, p)
      sign = +1 if the province is a structural net importer of c (调入):
             it pays freight to bring the good in, so local price > hub;
           = −1 if a structural net exporter (调出):
             it must absorb freight to ship out, so local price < hub.

freight(c, p) = rate(c) [元/吨·km] × distance(p → hub) [km].

Data sources (public, approximate — meant to be refined):
* distance: great-circle / road distance from each provincial capital to the
  central national grain-logistics hub Zhengzhou (Henan);
* rate: blended road+rail freight rates for Chinese agricultural products
  (bulk staples ≈0.15 元/吨·km rail-heavy; refrigerated meat/dairy/aquatic and
  perishable vegetables/fruit ≈0.5 元/吨·km).  See e.g. 交通运输部公路水路运价、
  中国物流与采购联合会农产品冷链物流报告.

Everything here is a single editable table so province-specific rates can be
substituted later.
"""

from __future__ import annotations

# road distance (km) from each province's capital to the hub 郑州 (Zhengzhou).
DIST_KM = {
    "北京": 690, "天津": 750, "河北": 410, "山西": 560, "内蒙古": 880,
    "辽宁": 1150, "吉林": 1450, "黑龙江": 1750, "上海": 980, "江苏": 700,
    "浙江": 1000, "安徽": 530, "福建": 1300, "江西": 800, "山东": 440,
    "河南": 150, "湖北": 530, "湖南": 800, "广东": 1500, "广西": 1600,
    "海南": 1900, "重庆": 1000, "四川": 1200, "贵州": 1300, "云南": 1700,
    "西藏": 2900, "陕西": 480, "甘肃": 1000, "青海": 1200, "宁夏": 1100,
    "新疆": 2900,
}

# blended freight rate (元/吨·km) by commodity group
_RATE_BULK = 0.15        # grains, oilseeds, meals, oils, sugar
_RATE_COLD = 0.50        # meat, eggs, milk, aquatic, vegetables, fruit

_COLD = {"PIGM", "CATM", "SHGM", "CHKM", "EGGS", "MILK", "FISH",
         "VEGT", "FRTO"}


def rate(ccode):
    return _RATE_COLD if ccode in _COLD else _RATE_BULK


def freight(ccode, prov_name):
    """元/吨 freight between the province and the national hub."""
    return rate(ccode) * DIST_KM.get(prov_name, 1000)


# cap the wedge so a local price never collapses or explodes (numerical +
# economic guard): |wedge| ≤ WEDGE_CAP · hub_price
WEDGE_CAP = 0.35
