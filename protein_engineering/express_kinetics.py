"""Express wet-lab enzyme kinetics analysis (Pain Point 6).

Designed for daily bench usability without sacrificing statistical honesty:
  - Accepts pasted TSV/CSV or 96-well plate layout tables, cleanly flagging
    censored instrument readouts (<LOQ, >ULOQ, OVRFLW) instead of crashing.
  - Fits three workhorse enzyme models via SciPy least_squares:
      1. Michaelis-Menten      : v = Vmax * S / (Km + S)
      2. Substrate Inhibition  : v = Vmax * S / (Km + S * (1 + S / Ki))
      3. Hill Cooperative      : v = Vmax * S^n / (K05^n + S^n)
  - Computes Wilks chi2(1) Profile-Likelihood 95% asymmetric confidence
    intervals & identifiability diagnostics for Michaelis-Menten Km & Vmax.
  - Calculates kcat (s^-1) and catalytic efficiency kcat/Km (M^-1 s^-1) when
    enzyme concentration [E] is supplied, with strict SI unit conversion.
  - Compares multiple variants directly against a WT reference (fold-change).

Does NOT touch frozen C.1 / C.2A / SQLite v3 schemas or tests.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
import re
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.optimize import brentq, least_squares, minimize_scalar

# Unit conversion factors to Molar (M) and seconds (s)
CONC_TO_M: Dict[str, float] = {
    "M": 1.0, "mM": 1e-3, "uM": 1e-6, "µM": 1e-6, "μM": 1e-6, "nM": 1e-9, "pM": 1e-12,
}
TIME_TO_S: Dict[str, float] = {
    "s": 1.0, "sec": 1.0, "min": 60.0, "h": 3600.0,
}

_CENSOR_RE = re.compile(r"^(?:[<>]=?\s*[\d.eE+-]+|OVRFLW|OVERFLOW|ULOQ|LLOQ|<LOQ|>ULOQ|BLQ|ND|NA|N/A)$", re.I)
_CHI2_95 = 3.841458820694124  # chi2(df=1).ppf(0.95)


@dataclass(frozen=True)
class CensoredPoint:
    variant: str
    substrate: str
    raw_value: str
    reason: str


@dataclass(frozen=True)
class ProfileCI:
    lower: Optional[float]
    upper: Optional[float]
    status: str  # "ESTIMATED" | "WEAK_OR_UNBOUNDED" | "NOT_COMPUTED"


@dataclass(frozen=True)
class ExpressFitResult:
    variant: str
    model: str                     # "michaelis_menten" | "substrate_inhibition" | "hill"
    n_points: int
    n_censored_excluded: int
    substrate_unit: str
    rate_unit: str
    vmax: float
    km: float                      # Km (MM / SubInh) or K0.5 (Hill)
    extra_param_name: str          # "" | "Ki" | "n_Hill"
    extra_param_value: Optional[float]
    r_squared: float
    rmse: float
    aic: float
    km_ci95: ProfileCI
    vmax_ci95: ProfileCI
    kcat_s_inv: Optional[float] = None
    kcat_over_km_m_inv_s_inv: Optional[float] = None
    substrates: Tuple[float, ...] = ()
    observed_rates: Tuple[float, ...] = ()
    fitted_rates: Tuple[float, ...] = ()
    warnings: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class VariantComparisonRow:
    variant: str
    is_wt: bool
    model: str
    vmax: float
    km: float
    km_ci_text: str
    vmax_ci_text: str
    kcat_s_inv: Optional[float]
    kcat_over_km: Optional[float]
    r_squared: float
    fold_vmax_vs_wt: Optional[float]
    fold_km_vs_wt: Optional[float]
    fold_kcat_km_vs_wt: Optional[float]
    warnings: str


def parse_kinetics_table_text(
    text: str,
    *,
    default_variant: str = "WT",
) -> Tuple[Dict[str, Tuple[List[float], List[float]]], List[CensoredPoint]]:
    """Parse pasted TSV/CSV kinetic data into {variant: ([S], [v])} + censored log.

    Accepts either 2 columns (S, v) or 3+ columns (variant, S, v[, blank]).
    Gracefully records censored instrument outputs (<LOQ, OVRFLW, >ULOQ) instead
    of raising parse errors.
    """
    grouped: Dict[str, Tuple[List[float], List[float]]] = {}
    censored: List[CensoredPoint] = []

    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in re.split(r"[\t,;]+", line) if p.strip() != ""]
        if len(parts) < 2:
            continue

        # Skip obvious header rows
        if re.search(r"[A-Za-z]", parts[0]) and len(parts) == 2 and not _CENSOR_RE.match(parts[1]):
            try:
                float(parts[0])
            except ValueError:
                continue
        if len(parts) >= 3:
            try:
                float(parts[1])
            except ValueError:
                if not _CENSOR_RE.match(parts[1]):
                    continue

        if len(parts) == 2:
            var, s_tok, v_tok, blank_tok = default_variant, parts[0], parts[1], None
        elif len(parts) == 3:
            # Distinguish (variant, S, v) vs (S, v, blank)
            try:
                float(parts[0])
                var, s_tok, v_tok, blank_tok = default_variant, parts[0], parts[1], parts[2]
            except ValueError:
                var, s_tok, v_tok, blank_tok = parts[0], parts[1], parts[2], None
        else:
            var, s_tok, v_tok, blank_tok = parts[0], parts[1], parts[2], parts[3]

        if _CENSOR_RE.match(v_tok):
            censored.append(CensoredPoint(var, s_tok, v_tok, "删失/超量程仪器读数，已标记并排除拟合"))
            continue

        try:
            s_val = float(s_tok)
            v_val = float(v_tok)
            if blank_tok is not None and not _CENSOR_RE.match(blank_tok):
                v_val -= float(blank_tok)
        except ValueError:
            censored.append(CensoredPoint(var, s_tok, v_tok, "非数值读数，已跳过"))
            continue

        if not (math.isfinite(s_val) and math.isfinite(v_val)) or s_val < 0:
            censored.append(CensoredPoint(var, s_tok, v_tok, "非法或负底物浓度，已跳过"))
            continue

        grouped.setdefault(var, ([], []))
        grouped[var][0].append(s_val)
        grouped[var][1].append(v_val)

    return grouped, censored


def parse_96well_plate_matrix(
    signal_matrix_text: str,
    layout_matrix_text: str,
    *,
    blank_label: str = "BLANK",
) -> Tuple[Dict[str, Tuple[List[float], List[float]]], List[CensoredPoint]]:
    """Parse a 96-well plate (8x12) signal matrix + matching layout matrix.

    Layout cell format:
        - 'BLANK' (mean subtracted from all sample wells)
        - 'Variant:Substrate' (e.g. 'WT:20', 'M1:160') or 'Substrate' (defaults to WT)
        - Empty / '-' / 'EMPTY' ignored.
    """
    def _rows(txt: str) -> List[List[str]]:
        out = []
        for line in str(txt or "").splitlines():
            if not line.strip():
                continue
            cells = [c.strip() for c in re.split(r"[\t,]", line)]
            # Strip optional leading row label A..H
            if cells and re.fullmatch(r"[A-Ha-h]", cells[0]):
                cells = cells[1:]
            # Skip column header row 1..12
            if len(cells) >= 3 and cells[0] == "1" and cells[1] == "2" and cells[2] == "3":
                continue
            out.append(cells)
        return out

    sig_rows = _rows(signal_matrix_text)
    lay_rows = _rows(layout_matrix_text)
    if not sig_rows or not lay_rows:
        raise ValueError("96 孔板信号矩阵或板位图为空")

    blanks: List[float] = []
    raw_samples: List[Tuple[str, float, str]] = []
    censored: List[CensoredPoint] = []

    for r_idx in range(min(len(sig_rows), len(lay_rows))):
        s_row, l_row = sig_rows[r_idx], lay_rows[r_idx]
        for c_idx in range(min(len(s_row), len(l_row))):
            label = l_row[c_idx].strip()
            val_tok = s_row[c_idx].strip()
            if not label or label.upper() in ("-", "EMPTY", "NONE"):
                continue
            if label.upper() == blank_label.upper():
                try:
                    v = float(val_tok)
                    if math.isfinite(v):
                        blanks.append(v)
                except ValueError:
                    pass
                continue
            if ":" in label:
                var, s_tok = [x.strip() for x in label.split(":", 1)]
            else:
                var, s_tok = "WT", label
            if _CENSOR_RE.match(val_tok):
                censored.append(CensoredPoint(var, s_tok, val_tok, f"孔位 {chr(65 + r_idx)}{c_idx + 1} 删失/超量程"))
                continue
            try:
                s_val = float(s_tok)
                raw_samples.append((var, s_val, val_tok))
            except ValueError:
                censored.append(CensoredPoint(var, s_tok, val_tok, f"孔位 {chr(65 + r_idx)}{c_idx + 1} 浓度无法解析"))

    blank_mean = float(np.mean(blanks)) if blanks else 0.0
    grouped: Dict[str, Tuple[List[float], List[float]]] = {}
    for var, s_val, val_tok in raw_samples:
        try:
            v = float(val_tok) - blank_mean
        except ValueError:
            censored.append(CensoredPoint(var, str(s_val), val_tok, "非数值信号"))
            continue
        if math.isfinite(v):
            grouped.setdefault(var, ([], []))
            grouped[var][0].append(s_val)
            grouped[var][1].append(v)
    return grouped, censored


def _mm_profile_ci(s: np.ndarray, v: np.ndarray, vmax_hat: float, km_hat: float, sse_min: float) -> Tuple[ProfileCI, ProfileCI]:
    """Compute Wilks chi2(1) 95% profile-likelihood asymmetric CIs for MM Km and Vmax."""
    n = len(s)
    if n < 5 or sse_min <= 1e-24 * max(1.0, float(np.sum(v * v))):
        na = ProfileCI(None, None, "NOT_COMPUTED")
        return na, na

    sse_target = sse_min * math.exp(_CHI2_95 / n)

    def sse_given_km(km_val: float) -> float:
        g = s / (km_val + s)
        denom = float(np.dot(g, g))
        if denom <= 0:
            return float("inf")
        vmax_opt = max(1e-12, float(np.dot(g, v)) / denom)
        r = v - vmax_opt * g
        return float(np.dot(r, r))

    def sse_given_vmax(vmax_val: float) -> float:
        # Minimize over log(Km) around log(km_hat)
        lo_log = math.log(max(km_hat, 1e-12)) - 12.0
        hi_log = math.log(max(km_hat, 1e-12)) + 12.0
        res = minimize_scalar(
            lambda lk: float(np.sum((v - vmax_val * s / (math.exp(lk) + s)) ** 2)),
            bounds=(lo_log, hi_log),
            method="bounded",
        )
        # Also test Km -> inf asymptotic limit (v -> 0)
        return min(float(res.fun), float(np.dot(v, v)))

    def find_bounds(hat: float, fn) -> ProfileCI:
        lo_bound: Optional[float] = None
        hi_bound: Optional[float] = None
        # Search downward
        prev_x = hat
        for step in range(1, 50):
            cand = hat * (0.75 ** step)
            if fn(cand) >= sse_target:
                try:
                    lo_bound = float(brentq(lambda x: fn(x) - sse_target, cand, prev_x, xtol=1e-9))
                except ValueError:
                    lo_bound = None
                break
            prev_x = cand
        # Search upward
        prev_x = hat
        for step in range(1, 50):
            cand = hat * (1.35 ** step)
            if fn(cand) >= sse_target:
                try:
                    hi_bound = float(brentq(lambda x: fn(x) - sse_target, prev_x, cand, xtol=1e-9))
                except ValueError:
                    hi_bound = None
                break
            prev_x = cand

        if lo_bound is not None and hi_bound is not None and hi_bound / max(lo_bound, 1e-15) < 100.0:
            return ProfileCI(round(lo_bound, 5), round(hi_bound, 5), "ESTIMATED")
        return ProfileCI(
            round(lo_bound, 5) if lo_bound is not None else None,
            round(hi_bound, 5) if hi_bound is not None else None,
            "WEAK_OR_UNBOUNDED",
        )

    return find_bounds(km_hat, sse_given_km), find_bounds(vmax_hat, sse_given_vmax)


def _compute_kcat(
    vmax: float,
    km: float,
    substrate_unit: str,
    rate_unit: str,
    enzyme_conc: Optional[float],
    enzyme_unit: str,
) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """Compute kcat (s^-1) and kcat/Km (M^-1 s^-1) if units are convertible to Molar & seconds."""
    if enzyme_conc is None or not math.isfinite(enzyme_conc) or enzyme_conc <= 0:
        return None, None, None
    if enzyme_unit not in CONC_TO_M:
        return None, None, f"酶浓度单位 {enzyme_unit} 非摩尔浓度，未计算 kcat"
    if "/" not in rate_unit:
        return None, None, f"速率单位 {rate_unit} 不含时间分母（如 uM/min），未计算 kcat"

    prod_u, time_u = [x.strip() for x in rate_unit.split("/", 1)]
    if prod_u not in CONC_TO_M or time_u not in TIME_TO_S:
        return None, None, f"速率单位 {rate_unit} 需为摩尔浓度/时间（如 uM/min 或 nM/s）才能换算 kcat"

    vmax_m_per_s = vmax * CONC_TO_M[prod_u] / TIME_TO_S[time_u]
    e_m = enzyme_conc * CONC_TO_M[enzyme_unit]
    kcat = vmax_m_per_s / e_m

    kcat_km: Optional[float] = None
    if substrate_unit in CONC_TO_M and km > 0:
        km_m = km * CONC_TO_M[substrate_unit]
        kcat_km = kcat / km_m
    return kcat, kcat_km, None


def fit_express_kinetics(
    substrates: Sequence[float],
    rates: Sequence[float],
    *,
    variant: str = "WT",
    model: str = "michaelis_menten",
    substrate_unit: str = "uM",
    rate_unit: str = "uM/min",
    enzyme_conc: Optional[float] = None,
    enzyme_unit: str = "nM",
    n_censored: int = 0,
) -> ExpressFitResult:
    """Fit MM, Substrate Inhibition, or Hill kinetics with diagnostics, profile CI, and kcat."""
    s = np.asarray(substrates, dtype=np.float64)
    v = np.asarray(rates, dtype=np.float64)
    if len(s) != len(v) or len(s) < 4:
        raise ValueError(f"{variant}: 至少需要 4 个有效数据点（当前 {len(s)}）")

    pos_s = s[s > 0]
    if len(np.unique(pos_s)) < 3:
        raise ValueError(f"{variant}: 至少需要 3 个不同正底物浓度")

    v_max_init = max(float(np.max(v)), 1e-6)
    s_med = float(np.median(pos_s))
    s_max = float(np.max(pos_s))
    warnings: List[str] = []

    if model == "michaelis_menten":
        def pred(p, x):
            return p[0] * x / (p[1] + x)
        res = least_squares(
            lambda p: pred(p, s) - v,
            x0=[v_max_init * 1.15, s_med],
            bounds=([1e-12, 1e-12], [np.inf, np.inf]),
            method="trf",
        )
        vmax_hat, km_hat = float(res.x[0]), float(res.x[1])
        extra_name, extra_val, k_params = "", None, 2
    elif model == "substrate_inhibition":
        if len(s) < 5:
            raise ValueError(f"{variant}: 底物抑制模型（3 参数）至少需要 5 个数据点")
        def pred(p, x):
            return p[0] * x / (p[1] + x * (1.0 + x / p[2]))
        res = least_squares(
            lambda p: pred(p, s) - v,
            x0=[v_max_init * 1.5, s_med * 0.5, s_max * 2.0],
            bounds=([1e-12, 1e-12, 1e-12], [np.inf, np.inf, np.inf]),
            method="trf",
        )
        vmax_hat, km_hat, extra_val = float(res.x[0]), float(res.x[1]), float(res.x[2])
        extra_name, k_params = "Ki", 3
    elif model == "hill":
        if len(s) < 5:
            raise ValueError(f"{variant}: Hill 协同模型（3 参数）至少需要 5 个数据点")
        def pred(p, x):
            xn = np.power(np.maximum(x, 0.0), p[2])
            return p[0] * xn / (p[1] ** p[2] + xn)
        res = least_squares(
            lambda p: pred(p, s) - v,
            x0=[v_max_init * 1.1, s_med, 1.0],
            bounds=([1e-12, 1e-12, 0.1], [np.inf, np.inf, 10.0]),
            method="trf",
        )
        vmax_hat, km_hat, extra_val = float(res.x[0]), float(res.x[1]), float(res.x[2])
        extra_name, k_params = "n_Hill", 3
    else:
        raise ValueError(f"不支持的模型: {model}")

    fitted = pred(res.x, s)
    residuals = v - fitted
    sse = float(np.dot(residuals, residuals))
    sst = float(np.sum((v - float(np.mean(v))) ** 2))
    r2 = 1.0 - sse / sst if sst > 0 else float("nan")
    rmse = math.sqrt(sse / len(s))
    aic = len(s) * math.log(max(sse / len(s), 1e-300)) + 2 * k_params

    # Coverage diagnostics (guard against R^2=1 trap!)
    if s_max < 1.5 * km_hat:
        warnings.append(f"最大底物浓度 ({s_max:g}) < 1.5×Km ({km_hat:.3g})，未达饱和区，Km/Vmax 可能高度相关或不可辨识")
    if float(np.min(pos_s)) > 2.0 * km_hat:
        warnings.append(f"最低正底物浓度 ({float(np.min(pos_s)):g}) > 2×Km ({km_hat:.3g})，缺少线性上升段，Km 估计不稳")
    if n_censored > 0:
        warnings.append(f"已自动标记并排除 {n_censored} 个删失/超量程读数")

    if model == "michaelis_menten":
        km_ci, vmax_ci = _mm_profile_ci(s, v, vmax_hat, km_hat, sse)
        if km_ci.status == "WEAK_OR_UNBOUNDED" or vmax_ci.status == "WEAK_OR_UNBOUNDED":
            warnings.append("剖面似然显示参数弱可辨识或区间单侧无界，请补充更宽底物浓度梯度")
    else:
        na = ProfileCI(None, None, "NOT_COMPUTED")
        km_ci, vmax_ci = na, na

    kcat, kcat_km, unit_warn = _compute_kcat(vmax_hat, km_hat, substrate_unit, rate_unit, enzyme_conc, enzyme_unit)
    if unit_warn:
        warnings.append(unit_warn)

    return ExpressFitResult(
        variant=variant,
        model=model,
        n_points=len(s),
        n_censored_excluded=n_censored,
        substrate_unit=substrate_unit,
        rate_unit=rate_unit,
        vmax=round(vmax_hat, 6),
        km=round(km_hat, 6),
        extra_param_name=extra_name,
        extra_param_value=round(extra_val, 6) if extra_val is not None else None,
        r_squared=round(r2, 5) if math.isfinite(r2) else float("nan"),
        rmse=round(rmse, 6),
        aic=round(aic, 3),
        km_ci95=km_ci,
        vmax_ci95=vmax_ci,
        kcat_s_inv=round(kcat, 6) if kcat is not None else None,
        kcat_over_km_m_inv_s_inv=round(kcat_km, 2) if kcat_km is not None else None,
        substrates=tuple(float(x) for x in s),
        observed_rates=tuple(float(x) for x in v),
        fitted_rates=tuple(round(float(x), 6) for x in fitted),
        warnings=tuple(warnings),
    )


def _fmt_ci(ci: ProfileCI) -> str:
    if ci.status == "NOT_COMPUTED":
        return "-"
    lo = f"{ci.lower:.4g}" if ci.lower is not None else "无下界"
    hi = f"{ci.upper:.4g}" if ci.upper is not None else "无上界"
    tag = " (弱辨识)" if ci.status == "WEAK_OR_UNBOUNDED" else ""
    return f"[{lo}, {hi}]{tag}"


def compare_variants_to_wt(
    fits: Sequence[ExpressFitResult],
    wt_variant: str = "WT",
) -> List[VariantComparisonRow]:
    """Compare fitted enzyme variants against WT (fold-change on Vmax, Km, kcat/Km)."""
    wt = next((f for f in fits if f.variant == wt_variant), None)
    if wt is None and fits:
        wt = fits[0]

    rows: List[VariantComparisonRow] = []
    for f in fits:
        is_wt = wt is not None and f.variant == wt.variant
        f_vmax = round(f.vmax / wt.vmax, 3) if (wt and wt.vmax > 0) else None
        f_km = round(f.km / wt.km, 3) if (wt and wt.km > 0) else None
        if wt and f.kcat_over_km_m_inv_s_inv and wt.kcat_over_km_m_inv_s_inv:
            f_eff = round(f.kcat_over_km_m_inv_s_inv / wt.kcat_over_km_m_inv_s_inv, 3)
        elif wt and wt.vmax > 0 and wt.km > 0 and f.km > 0:
            # Relative catalytic efficiency proxy (Vmax/Km) when [E] is equal
            f_eff = round((f.vmax / f.km) / (wt.vmax / wt.km), 3)
        else:
            f_eff = None

        rows.append(
            VariantComparisonRow(
                variant=f.variant,
                is_wt=is_wt,
                model=f.model,
                vmax=f.vmax,
                km=f.km,
                km_ci_text=_fmt_ci(f.km_ci95),
                vmax_ci_text=_fmt_ci(f.vmax_ci95),
                kcat_s_inv=f.kcat_s_inv,
                kcat_over_km=f.kcat_over_km_m_inv_s_inv,
                r_squared=f.r_squared,
                fold_vmax_vs_wt=f_vmax,
                fold_km_vs_wt=f_km,
                fold_kcat_km_vs_wt=f_eff,
                warnings="；".join(f.warnings),
            )
        )
    return rows
