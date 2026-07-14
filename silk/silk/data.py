"""SILK-MGA data layer (port of the data-reading & benchmark-processing
part of bench.gms).

Loads every input workbook (via :mod:`silk.gdxxrw`, which now reads both
.xlsx and legacy .xls), assembles the raw supply/demand/trade table
RAWDATA(i, r, t, var), and performs the base-year (2023) processing:
meal reclassification, biofuel/sugar production floors, OTH residual,
ROW world-balance rebalancing, and the base price block.

Quantities are kept in the model's internal units (GAMS divides the raw
1000-tonne / 1000-ha figures by 1000 -> million t / million ha).
"""

from __future__ import annotations

import os
import numpy as np

from silk.gdxxrw import load_symbols


# region / commodity master lists (order fixed here; matches GAMS sets)
REGIONS = ["usa", "e15", "jpn", "can", "mex", "brz", "arg", "chn", "ind",
           "aus", "nzl", "kor", "rus", "pak", "ukr", "tha", "egy", "idn",
           "irn", "mys", "vnm", "tur", "phl", "row"]

VARS = ["begstk", "endstk", "area", "prd", "con", "fee", "foo", "fue",
        "cru", "exp", "imp", "oth"]


def _up(s):
    return s.strip().upper()


class Data:
    def __init__(self, silk_dir, base="2023", prev="2022"):
        self.dir = silk_dir
        self.base = base
        self.prev = prev
        self._load()
        self._sets()
        self._assemble_rawdata()
        self._base_process()

    # ------------------------------------------------------------------
    def _f(self, name):
        return os.path.join(self.dir, name)

    def _load(self):
        d = self._f
        # main workbook: sets + per-region raw data tables
        self.m0 = load_symbols(d("0model_update20250315.xlsx"), "Index!A1")
        # elasticities / policy / prices (legacy .xls)
        self.ep = load_symbols(d("elasticityPolicyPrice_update20250315.xls"),
                               "Index!A1")
        self.bio = load_symbols(d("bioElasticities_update20250315.xlsx"),
                                "Index!A1")
        self.fuec = load_symbols(d("fueConv_update20250315.xlsx"), "INDEX!A1")
        self.sugc = load_symbols(d("sugConv_update20250315.xlsx"), "INDEX!A1")
        self.macro = load_symbols(d("Macrodata_update20250315.xlsx"),
                                  "Index!A1")
        self.tar = load_symbols(d("TariffCuts.xlsx"), "INDEX!A1")
        self.trans = load_symbols(d("transfact.xls"), "INDEX!A1")
        self.magic = load_symbols(d("magic.xls"), "INDEX!A1")
        self.magicA = load_symbols(d("magicA.xls"), "INDEX!A1")
        self.magicB = load_symbols(d("magicB.xls"), "INDEX!A1")
        self.usap = load_symbols(d("USApolicies.xls"), "INDEX!A1")

    # ------------------------------------------------------------------
    def _sets(self):
        self.I = [c for c in self._order_commods()]
        self.R = [_up(r) for r in REGIONS]
        self.nI, self.nR = len(self.I), len(self.R)
        self.ii = {c: k for k, c in enumerate(self.I)}
        self.ri = {r: k for k, r in enumerate(self.R)}

        # commodity subsets (from sets.gms)
        S = lambda *x: set(_up(v) for v in x)
        self.crop = S("ric", "whe", "crn", "ocg", "sbs", "nbs", "rbs", "oto",
                      "ctn", "sca", "sbe")
        self.oilseed = S("sbs", "nbs", "rbs")
        self.oil = S("sbo", "nbo", "rbo")
        self.meal = S("sbm", "nbm", "rbm")
        self.meat = S("bfv", "prk", "plm", "mlk")
        self.dairy = S("but", "che", "ndm", "fmk", "wdm", "oda")
        self.milk = S("mlk")
        self.sugar = S("sug")
        self.scsb = S("sca", "sbe")
        self.fuel = S("eth", "bdi")
        self.feedstock = S("crn", "whe", "ocg", "sca", "sbe", "oto", "rbo",
                           "sbo", "ric", "nbo")
        self.feed = S("ric", "whe", "crn", "ocg", "oto", "ddg") | self.meal | \
            self.oil | self.oilseed
        self.progcrop = S("ric", "whe", "crn", "ocg", "sbs", "nbs", "rbs",
                          "ctn", "sug")
        # traded vs non-traded
        self.intrd = S("fmk", "oda", "sca", "sbe")
        self.itrd = (set(self.I) - self.intrd - self.milk)
        # oilseed -> (oil, meal) mapping
        self.seed2om = {"SBS": ("SBO", "SBM"), "NBS": ("NBO", "NBM"),
                        "RBS": ("RBO", "RBM")}
        # food set (approx: all except milk & pure inputs; see sets.gms)
        self.food = (set(self.I) - self.milk - S("sca", "sbe", "ddg", "eth",
                     "bdi") ) | self.meal
        # dynamic-set masks filled during base processing

    def _order_commods(self):
        # keep a stable, GAMS-like commodity order
        order = ["ric", "whe", "crn", "ocg", "sbs", "sbo", "sbm", "nbs", "nbo",
                 "nbm", "rbs", "rbo", "rbm", "ddg", "eth", "bdi", "oto", "ctn",
                 "sug", "sca", "sbe", "bfv", "prk", "plm", "mlk", "but", "che",
                 "ndm", "fmk", "wdm", "oda"]
        present = set(_up(c) for c in self.m0["I"])
        return [_up(c) for c in order if _up(c) in present]

    # ------------------------------------------------------------------
    def _assemble_rawdata(self):
        """RAWDATA[var] -> array (nI, nR) for base & prev years, /1000."""
        self.raw = {}       # (var, year) -> (nI,nR) array
        years = [self.prev, self.base]
        for var in VARS:
            for y in years:
                self.raw[(var, y)] = np.zeros((self.nI, self.nR))
        for r in self.R:
            tbl = self.m0.get(r)
            if tbl is None:
                raise KeyError(f"world-data table missing for region {r}")
            ci = self.ri[r]
            for (com, yr, v), val in tbl.items():
                key = (_up(v), yr)
                if key[0].lower() in VARS and yr in years and _up(com) in self.ii:
                    self.raw[(key[0].lower(), yr)][self.ii[_up(com)], ci] = \
                        val / 1000.0
        # derive yield where area>0
        for y in years:
            area = self.raw[("area", y)]
            prd = self.raw[("prd", y)]
            with np.errstate(divide="ignore", invalid="ignore"):
                yld = np.where(area > 0, prd / area, 0.0)
            self.raw[("yield", y)] = yld

    # ------------------------------------------------------------------
    def _base_process(self):
        """Base-year (2023) benchmark data processing (bench.gms §3)."""
        b = self.base
        g = lambda v: self.raw[(v, b)].copy()
        BEG, END = g("begstk"), g("endstk")
        AREA, PRD, CON = g("area"), g("prd"), g("con")
        FEE, FOO, FUE, CRU = g("fee"), g("foo"), g("fue"), g("cru")
        EXP, IMP = g("exp"), g("imp")

        # meal: fold food & fuel demand into feed, then zero them
        for m in self.meal:
            i = self.ii[m]
            FEE[i] += FOO[i] + FUE[i]
            FOO[i] = 0.0
            FUE[i] = 0.0

        # OTH residual (base): CON - FUE - FOO - FEE - CRU ; milk oth = 0
        OTH = CON - FUE - FOO - FEE - CRU
        for mk in self.milk:
            OTH[self.ii[mk]] = 0.0
        OTH[np.abs(OTH) < 1e-9] = 0.0

        # ---- ROW world-balance rebalancing --------------------------
        # werr(i) = sum_r EXP - sum_r IMP ; add to ROW imports & consumption
        ir_row = self.ri["ROW"]
        werr = EXP.sum(axis=1) - IMP.sum(axis=1)
        for i in range(self.nI):
            IMP[i, ir_row] += werr[i]
            # distribute the consumption change across foo/fee/oth/cru/fue
            comps = np.array([FOO[i, ir_row], FEE[i, ir_row], OTH[i, ir_row],
                              CRU[i, ir_row], FUE[i, ir_row]])
            tot = comps.sum()
            if tot > 1e-9:
                sh = comps / tot
                FOO[i, ir_row] += werr[i] * sh[0]
                FEE[i, ir_row] += werr[i] * sh[1]
                OTH[i, ir_row] += werr[i] * sh[2]
                CRU[i, ir_row] += werr[i] * sh[3]
                FUE[i, ir_row] += werr[i] * sh[4]
            else:
                OTH[i, ir_row] += werr[i]
            CON[i, ir_row] += werr[i]
            # if ROW became a net exporter, move the negative import to exports
            if IMP[i, ir_row] <= 0:
                EXP[i, ir_row] -= IMP[i, ir_row]
                IMP[i, ir_row] = 0.0

        self.NET0 = EXP - IMP
        # stash base quantities
        self.q0 = dict(BEG=BEG, END=END, AREA=AREA, PRD=PRD, CON=CON, FEE=FEE,
                       FOO=FOO, FUE=FUE, CRU=CRU, EXP=EXP, IMP=IMP, OTH=OTH,
                       YLD=g("yield"))

        # world-balance check (GAMS asserts ~1e-8 after rebalancing)
        self.world_imbalance = np.abs(EXP.sum(axis=1) - IMP.sum(axis=1))
        account_error = PRD + BEG + IMP - CON - END - EXP
        for name, values in self.q0.items():
            if not np.isfinite(values).all():
                raise ValueError(f"non-finite base data in {name}")
            if values.min() < -1e-9:
                raise ValueError(f"negative base data in {name}: {values.min()}")
        if self.world_imbalance.max() > 1e-8:
            raise ValueError("world trade does not balance after ROW closure")
        max_account_error = float(np.max(np.abs(account_error)))
        if max_account_error > 1e-8:
            i, r = np.unravel_index(np.argmax(np.abs(account_error)),
                                    account_error.shape)
            raise ValueError(
                "base material-balance identity does not close: "
                f"{self.I[i]}/{self.R[r]} error={account_error[i, r]:.6g}")

    # ------------------------------------------------------------------
    def summary(self):
        print(f"SILK data: {self.nI} commodities x {self.nR} regions, "
              f"base {self.base} (prev {self.prev})")
        print("max world trade imbalance after ROW rebalance:",
              float(self.world_imbalance.max()))
        ci, ri = self.ii, self.ri
        print("CHN base-year sample (million t):")
        for c in ["RIC", "WHE", "CRN", "SBS", "BFV", "PRK"]:
            i = ci[c]
            print(f"  {c}: PRD={self.q0['PRD'][i,ri['CHN']]:.3f} "
                  f"CON={self.q0['CON'][i,ri['CHN']]:.3f} "
                  f"IMP={self.q0['IMP'][i,ri['CHN']]:.3f} "
                  f"EXP={self.q0['EXP'][i,ri['CHN']]:.3f}")


if __name__ == "__main__":
    dirp = os.environ.get(
        "SILK_DIR", "/root/data/CASM/SILK Model/baseline/2027")
    Data(dirp).summary()
