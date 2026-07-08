"""AGMEMOD-style exogenous land limits for the CASM land closure.

AGMEMOD (MODEL/Submodel/Baseline/Equations_XX.gms) fixes total land
TL_AHA exogenously, derives the usable agricultural area UAA as an
identity and closes crop areas through shares that must add to one.
The Python port expresses the same economics as one complementarity
pair per year (see casm.model):

    ALIM(t) - SUM(c, AC(c,t)) >= 0   perp   PLAND(t) >= 0

This module only builds the exogenous ALIM(t) paths passed to
run_base(land_limit=...).  Units: 10k ha, same as AC/TAC0.
"""

from .data import TBASE, TC


def red_line(d, level=None, start=None):
    """Constant cap on total sown area for every projection year
    (the "耕地红线" case).  Default level: the base-year total TAC0."""
    lv = float(level) if level is not None else float(d.TAC0[TBASE])
    return {t: lv for t in TC if start is None or int(t) >= int(start)}


def linear_path(d, end_level, start_level=None):
    """ALIM falling (or rising) linearly from start_level (default:
    base-year total TAC0) in the first projection year to end_level in
    the last one."""
    s = float(start_level) if start_level is not None else float(d.TAC0[TBASE])
    e = float(end_level)
    nyr = len(TC)
    return {t: s + (e - s) * (i + 1) / nyr for i, t in enumerate(TC)}
