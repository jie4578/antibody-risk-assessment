"""Offline clinical-stage antibody reference traffic lights (Jain et al. PNAS 2017, N=137).

Provides TAP-style green / amber / red developability flags purely from the
empirical aggregate quantile distribution of 137 clinical-stage mAbs — no raw
dataset files or network access needed at runtime.

Traffic-light convention (aligned with Raybould et al., PNAS 2019 TAP):
    - GREEN : within the 5th–95th empirical percentile of clinical-stage mAbs.
    - AMBER : within observed clinical min–max, but in the extreme 5% tail(s).
    - RED   : outside the observed Jain 137 clinical range, OR carries a hard
              CMC liability (unpaired free Cys / Fab CDR N-glycosylation).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Dict, List, Optional, Tuple

from .biophysics import PairedFvBiophysics
from .liabilities import LiabilityHit, PairedAntibodyAnalysisV3


@dataclass(frozen=True)
class ReferenceMetricSpec:
    key: str
    label_zh: str
    unit: str
    min_val: float
    p5: float
    p25: float
    median: float
    p75: float
    p95: float
    max_val: float
    # "both" = extreme low OR high is flagged; "high" = only high tail; "low" = only low tail
    risk_tail: str
    rationale_zh: str


# Exact empirical quantiles computed on Jain et al. 2017 (N=137 clinical mAbs, IMGT-anchor v3)
JAIN137_REFERENCE: Tuple[ReferenceMetricSpec, ...] = (
    ReferenceMetricSpec(
        key="total_cdr_length",
        label_zh="IMGT CDR 总长度",
        unit="aa",
        min_val=40.0, p5=43.0, p25=46.0, median=48.0, p75=50.0, p95=54.0, max_val=59.0,
        risk_tail="both",
        rationale_zh="过长 CDR 环增加构象柔性、自相互作用（SMAC）与蛋白酶切风险",
    ),
    ReferenceMetricSpec(
        key="cdr_h3_length",
        label_zh="CDR-H3 长度",
        unit="aa",
        min_val=5.0, p5=8.0, p25=11.0, median=12.0, p75=14.0, p95=18.2, max_val=23.0,
        risk_tail="high",
        rationale_zh="超长 CDR-H3 与疏水表面暴露及 SMAC/HIC 滞留显著相关",
    ),
    ReferenceMetricSpec(
        key="fv_pi",
        label_zh="配对 Fv 理论 pI",
        unit="",
        min_val=4.782, p5=5.383, p25=6.658, median=8.153, p75=8.935, p95=9.329, max_val=9.611,
        risk_tail="both",
        rationale_zh="过高 pI 易引起非特异性黏附（PSR/AC-SINS）与组织清除加快；接近制剂 pH 易沉淀",
    ),
    ReferenceMetricSpec(
        key="fv_net_charge_ph60",
        label_zh="Fv 净电荷 (pH 6.0)",
        unit="e",
        min_val=-4.665, p5=-1.678, p25=0.817, median=2.774, p75=4.735, p95=7.197, max_val=9.745,
        risk_tail="both",
        rationale_zh="Jain 137 中与 PSR（ρ=+0.386）、AC-SINS（ρ=+0.335）关联最强的静电指标",
    ),
    ReferenceMetricSpec(
        key="fv_csp_ph74",
        label_zh="电荷对称参数 FvCSP (pH 7.4)",
        unit="e²",
        min_val=-19.156, p5=-7.065, p25=-1.531, median=-0.223, p75=1.481, p95=6.508, max_val=11.636,
        risk_tail="low",
        rationale_zh="显著负值表示 VH 与 VL 带相反净电荷，易形成偶极自吸引导致高浓度黏度升高（Sharma 2014）",
    ),
    ReferenceMetricSpec(
        key="cdr_aromatic_count",
        label_zh="CDR 芳香族残基数 (F+W+Y)",
        unit="aa",
        min_val=4.0, p5=6.0, p25=8.0, median=10.0, p75=11.0, p95=13.2, max_val=15.0,
        risk_tail="high",
        rationale_zh="Jain 137（ρ=+0.357）与 AIntibody（ρ=+0.646）中最强的 HIC 疏水性驱动因子",
    ),
    ReferenceMetricSpec(
        key="cdr_max_hydro_patch5",
        label_zh="CDR 局部疏水窗口 (5 aa)",
        unit="",
        min_val=-0.080, p5=0.196, p25=0.800, median=1.000, p75=1.420, p95=2.648, max_val=3.160,
        risk_tail="high",
        rationale_zh="局部连续疏水片段增加聚集与非特异性结合风险",
    ),
)

_SPEC_BY_KEY: Dict[str, ReferenceMetricSpec] = {s.key: s for s in JAIN137_REFERENCE}


@dataclass(frozen=True)
class MetricFlag:
    key: str
    label_zh: str
    value: float
    unit: str
    flag: str              # "GREEN" | "AMBER" | "RED"
    percentile_approx: int # 0..100 piecewise-linear estimate against Jain 137
    clinical_range: str    # e.g. "p5–p95: 5.38–9.33 (范围 4.78–9.61)"
    note: str

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ClinicalAssessment:
    overall_flag: str                # "GREEN" | "AMBER" | "RED"
    green_count: int
    amber_count: int
    red_count: int
    hard_chemical_red_flags: Tuple[str, ...]
    metrics: Tuple[MetricFlag, ...]
    summary_zh: str

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _approx_percentile(value: float, spec: ReferenceMetricSpec) -> int:
    knots = (
        (spec.min_val, 0.0),
        (spec.p5, 5.0),
        (spec.p25, 25.0),
        (spec.median, 50.0),
        (spec.p75, 75.0),
        (spec.p95, 95.0),
        (spec.max_val, 100.0),
    )
    if value <= knots[0][0]:
        return 0
    if value >= knots[-1][0]:
        return 100
    for (x0, y0), (x1, y1) in zip(knots, knots[1:]):
        if x0 <= value <= x1:
            if x1 == x0:
                return int(round(0.5 * (y0 + y1)))
            frac = (value - x0) / (x1 - x0)
            return int(round(y0 + frac * (y1 - y0)))
    return 50


def _evaluate_metric(value: float, spec: ReferenceMetricSpec) -> MetricFlag:
    if value is None or not math.isfinite(value):
        return MetricFlag(
            key=spec.key, label_zh=spec.label_zh, value=float("nan"), unit=spec.unit,
            flag="AMBER", percentile_approx=50,
            clinical_range=f"p5–p95: {spec.p5:.2f}–{spec.p95:.2f}",
            note="指标缺失（可能未完成 IMGT 切分）",
        )

    pct = _approx_percentile(value, spec)
    flag = "GREEN"
    note = "位于 137 个临床抗体 5%–95% 常规区间内"

    if spec.risk_tail in ("both", "low"):
        if value < spec.min_val:
            flag = "RED"
            note = f"低于全部 137 个临床抗体下限 ({spec.min_val:.2f})：{spec.rationale_zh}"
        elif value < spec.p5:
            flag = "AMBER"
            note = f"落入临床抗体最低 5% 边缘区 (< {spec.p5:.2f})：{spec.rationale_zh}"

    if spec.risk_tail in ("both", "high") and flag != "RED":
        if value > spec.max_val:
            flag = "RED"
            note = f"高于全部 137 个临床抗体上限 ({spec.max_val:.2f})：{spec.rationale_zh}"
        elif value > spec.p95 and flag == "GREEN":
            flag = "AMBER"
            note = f"落入临床抗体最高 5% 边缘区 (> {spec.p95:.2f})：{spec.rationale_zh}"

    return MetricFlag(
        key=spec.key,
        label_zh=spec.label_zh,
        value=round(float(value), 3),
        unit=spec.unit,
        flag=flag,
        percentile_approx=pct,
        clinical_range=f"常规(p5–p95): {spec.p5:.2f}–{spec.p95:.2f} | 全范围: {spec.min_val:.2f}–{spec.max_val:.2f}",
        note=note,
    )


def evaluate_clinical_flags(
    biophysics: PairedFvBiophysics,
    liabilities: Tuple[LiabilityHit, ...] = (),
) -> ClinicalAssessment:
    """Evaluate a paired Fv antibody against the Jain 2017 (N=137) clinical reference."""
    values = {
        "total_cdr_length": float(biophysics.total_cdr_length),
        "cdr_h3_length": float(biophysics.cdr_h3_length),
        "fv_pi": float(biophysics.fv_pi),
        "fv_net_charge_ph60": float(biophysics.fv_net_charge_ph60),
        "fv_csp_ph74": float(biophysics.fv_csp_ph74),
        "cdr_aromatic_count": float(biophysics.cdr_aromatic_count),
        "cdr_max_hydro_patch5": float(biophysics.cdr_max_hydro_patch5),
    }
    flags = tuple(_evaluate_metric(values[spec.key], spec) for spec in JAIN137_REFERENCE)

    hard_red: List[str] = []
    for hit in liabilities:
        if hit.category == "unpaired_cys":
            hard_red.append(f"{hit.chain} 未配对半胱氨酸 C@{hit.start}({hit.region})")
        elif hit.category == "n_glycosylation" and hit.in_cdr:
            hard_red.append(f"{hit.chain} CDR 区 N-糖基化 {hit.motif}@{hit.start}({hit.region})")

    green_n = sum(1 for m in flags if m.flag == "GREEN")
    amber_n = sum(1 for m in flags if m.flag == "AMBER")
    red_n = sum(1 for m in flags if m.flag == "RED")

    if red_n > 0 or hard_red:
        overall = "RED"
    elif amber_n > 0:
        overall = "AMBER"
    else:
        overall = "GREEN"

    badge = {"GREEN": "🟢 常规临床区", "AMBER": "🟡 边缘预警", "RED": "🔴 高危红灯"}[overall]
    parts = [f"临床参照体检（Jain 137）：{badge}（绿 {green_n} / 黄 {amber_n} / 红 {red_n}"]
    if hard_red:
        parts[0] += f"；硬性 CMC 红灯 {len(hard_red)} 项：{'、'.join(hard_red[:3])}"
    parts[0] += "）"
    return ClinicalAssessment(
        overall_flag=overall,
        green_count=green_n,
        amber_count=amber_n,
        red_count=red_n,
        hard_chemical_red_flags=tuple(hard_red),
        metrics=flags,
        summary_zh=parts[0],
    )


def assess_paired_v3(analysis: PairedAntibodyAnalysisV3) -> ClinicalAssessment:
    """Convenience wrapper from a PairedAntibodyAnalysisV3."""
    return evaluate_clinical_flags(analysis.biophysics, analysis.all_liabilities)
