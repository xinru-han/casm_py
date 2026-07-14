"""AGMEMOD-inspired exogenous sown-area limits for the CASM land closure.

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


def _level(value, name):
    value = float(value)
    if not (value > 0.0 and value < float("inf")):
        raise ValueError(f"{name} must be finite and positive, got {value!r}")
    return value


def red_line(d, level=None, start=None):
    """Constant cap on total sown area for every projection year
    (a constant sown-area-cap case).  Default level: base-year TAC0.

    Despite the historical function name, this is not a physical-cropland or
    statutory red-line measure: CASM ``AC`` is sown area and includes multiple
    cropping.
    """
    lv = _level(level if level is not None else d.TAC0[TBASE], "level")
    return {t: lv for t in TC if start is None or int(t) >= int(start)}


def linear_path(d, end_level, start_level=None):
    """Interpolate ALIM from the base-year level to ``end_level``.

    ``start_level`` belongs to the year immediately before ``TC`` (2025 in
    the current model), so the first projection year is one interpolation
    step away and the final projection year equals ``end_level``.
    """
    s = _level(start_level if start_level is not None else d.TAC0[TBASE],
               "start_level")
    e = _level(end_level, "end_level")
    nyr = len(TC)
    return {t: s + (e - s) * (i + 1) / nyr for i, t in enumerate(TC)}
