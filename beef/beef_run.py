"""Run the full beef trade-policy scenario matrix and compare with the
June-2026 reference results (beef_all_scenarios_summary.csv).

Writes to the Beef folder:
  beef_python_results.csv   every scenario (production, net import,
                            producer/consumer price) from this model
  beef_comparison.csv       side-by-side with the reference run and the
                            deviation on each quantity
"""

import os
import csv
import numpy as np
import pandas as pd

from beef_policy import BeefPolicy, MU, TAU_INDEX, omega

OUT = "/root/data/CASM/CASM_Simulation/Beef"
REF = os.path.join(OUT, "beef_sim", "情景结果汇总_精细方案",
                   "beef_all_scenarios_summary.csv")

# beef base producer price used by the June run (data vintage alignment)
BASE_PP_JUN = 27542.5

# tariff / exchange / combo import-price indices (from the md scenario tables)
TARIFF = {"关税基准_12pct": 1.0, "关税1-1_6pct": 0.946429, "关税1-2_8pct": 0.964286,
          "关税1-3_10pct": 0.982143, "关税1-4_14pct": 1.017857,
          "关税1-5_16pct": 1.035714, "关税1-6_18pct": 1.053571,
          "关税1-7_20pct": 1.071429, "关税1-8_22pct": 1.089286,
          "关税1-9_25pct": 1.116071}
EXCH = {"汇率基准": 1.0, "汇率2-1_+1.5pct": 1.015, "汇率2-2_+4.5pct": 1.045,
        "汇率2-3_+6.5pct": 1.065, "汇率2-4_-1.5pct": 0.985,
        "汇率2-5_-4.5pct": 0.955, "汇率2-6_-6.5pct": 0.935}
COMBO = {"组合基准": 1.0, "组合3-1_t8_fx+4.5": 1.007679, "组合3-2_t8_fx-4.5": 0.920893,
         "组合3-3_t16_fx+4.5": 1.082321, "组合3-4_t16_fx-4.5": 0.989107,
         "组合3-5_t20_fx+4.5": 1.119643, "组合3-6_t20_fx-4.5": 1.023214}
# quota scenarios: code -> (year, quota)
QUOTA_STATIC = {"Sq1": 263.381958, "Sq2": 268.681959,
                "Sq3": 274.081958, "Sq4": 279.581958}
QUOTA_DYNAMIC = {"Sq5": ("2026", 268.681959), "Sq6": ("2027", 274.081958),
                 "Sq7": ("2028", 279.581958)}
ALPHAS = [round(0.1 * i, 1) for i in range(10)]   # 0.0 .. 0.9


def main():
    bp = BeefPolicy(price_scale=BASE_PP_JUN / 24870.0)
    rows = []

    def add(code, group, year, **kw):
        rows.append(dict(scenario_code=code, scenario_group=group,
                         year=year, **kw))

    # baseline path
    for y in ("2025", "2026", "2027", "2028"):
        b = bp.baseline(y)
        add("baseline", "baseline", y, production=b["production"],
            net_import=b["net_import"],
            producer_price=b["producer_price"] * bp.scale,
            consumer_price=b["producer_price"] * bp.scale * MU)

    # M0 (baseline net import) per year, from this model's own baseline
    M0 = {y: bp.baseline(y)["net_import"] for y in
          ("2025", "2026", "2027", "2028")}

    # quota static 2025
    for code, Q in QUOTA_STATIC.items():
        for i, a in enumerate(ALPHAS, 1):
            r = bp.solve_quota("2025", Q, a, M0["2025"])
            add(f"{code}-a{i}", "quota_static_2025", "2025", alpha=a, quota=Q,
                target_net_import=r["target_net_import"],
                net_import=r["net_import"], production=r["production"],
                weighted_tariff_index=r["weighted_tariff_index"],
                producer_price=r["producer_price"],
                consumer_price=r["consumer_price"])

    # quota dynamic 2026-2028
    for code, (year, Q) in QUOTA_DYNAMIC.items():
        for i, a in enumerate(ALPHAS, 1):
            r = bp.solve_quota(year, Q, a, M0[year])
            add(f"{code}-a{i}", "quota_dynamic_2026_2028", year, alpha=a,
                quota=Q, target_net_import=r["target_net_import"],
                net_import=r["net_import"], production=r["production"],
                weighted_tariff_index=r["weighted_tariff_index"],
                producer_price=r["producer_price"],
                consumer_price=r["consumer_price"])

    # tariff / exchange / combo (static + dynamic), price-driven
    for group_name, table, static_group, dyn_group in [
            ("tariff", TARIFF, "tariff_static_2025", "tariff_dynamic_2026_2028"),
            ("exchange", EXCH, "exchange_static_2025", "exchange_dynamic_2026_2028"),
            ("combo", COMBO, "combo_static_2025", "combo_dynamic_2026_2028")]:
        for code, idx in table.items():
            r = bp.solve_tariff("2025", idx)
            add(code, static_group, "2025", import_price_index=idx,
                net_import=r["net_import"], production=r["production"],
                producer_price=r["producer_price"],
                consumer_price=r["consumer_price"])
            for year in ("2026", "2027", "2028"):
                r = bp.solve_tariff(year, idx)
                add(code, dyn_group, year, import_price_index=idx,
                    net_import=r["net_import"], production=r["production"],
                    producer_price=r["producer_price"],
                    consumer_price=r["consumer_price"])

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "beef_python_results.csv"), index=False,
              encoding="utf-8-sig")
    print(f"wrote beef_python_results.csv ({len(df)} rows)")
    compare(df)


def compare(mine):
    ref = pd.read_csv(REF)
    ref["year"] = ref["year"].astype(str)
    mine = mine.copy()
    mine["year"] = mine["year"].astype(str)
    keys = ["scenario_code", "year"]
    cols = ["production", "net_import", "producer_price", "consumer_price"]
    m = mine.set_index(keys)
    r = ref.set_index(keys)
    out = []
    for k in m.index:
        if k not in r.index:
            continue
        rr = r.loc[k]
        if isinstance(rr, pd.DataFrame):
            rr = rr.iloc[0]
        row = {"scenario_code": k[0], "year": k[1],
               "group": m.loc[k, "scenario_group"]}
        for c in cols:
            mv, rv = m.loc[k, c], rr[c]
            row[f"{c}_py"] = mv
            row[f"{c}_ref"] = rv
            row[f"{c}_pct_dev"] = (mv - rv) / rv * 100 if rv else np.nan
        out.append(row)
    cmp = pd.DataFrame(out)
    cmp.to_csv(os.path.join(OUT, "beef_comparison.csv"), index=False,
               encoding="utf-8-sig")
    print(f"wrote beef_comparison.csv ({len(cmp)} rows)\n")
    print("max |%dev| vs June reference, by group:")
    g = cmp.groupby("group")[[f"{c}_pct_dev" for c in cols]].apply(
        lambda x: x.abs().max())
    with pd.option_context("display.width", 200,
                           "display.float_format", lambda v: f"{v:.4f}"):
        print(g.to_string())
    print("\noverall max |%dev|:")
    for c in cols:
        print(f"  {c:16s} {cmp[f'{c}_pct_dev'].abs().max():.4f}%")


if __name__ == "__main__":
    main()
