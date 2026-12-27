"""Lightweight Desktop presentation helpers for antibody_bio v3 and ESM2 LLR."""

from __future__ import annotations

from typing import List, Optional, Tuple

from antibody_bio import (
    ChainAnalysisV3,
    ClinicalAssessment,
    LiabilityHit,
    PairedAntibodyAnalysisV3,
    StructureAnalysis3D,
    analyze_antibody_v3,
    analyze_chain_v3,
    assess_paired_v3,
)

CATEGORY_ZH = {
    "deamidation": "脱酰胺",
    "isomerization": "异构化",
    "met_oxidation": "甲硫氨酸氧化",
    "trp_oxidation": "色氨酸氧化",
    "acid_cleavage": "酸性裂解(DP)",
    "n_glycosylation": "N-糖基化",
    "unpaired_cys": "未配对半胱氨酸",
    "extra_cys_pair": "CDR3 成对半胱氨酸",
    "nterm_pyroglu": "N端焦谷氨酸环化",
    "integrin_motif": "整合素/多反应基序",
}

SEVERITY_ZH = {
    "high": "高",
    "medium": "中",
    "low": "低",
    "info": "提示",
}

TIER_ZH = {
    "favorable": "进化有利",
    "neutral": "中性可耐受",
    "caution": "需谨慎",
    "deleterious": "高保守禁忌",
}

CHAIN_TYPE_ZH = {
    "VH": "重链 VH",
    "VK": "κ 轻链 (Vκ)",
    "VL": "λ 轻链 (Vλ)",
    "UNKNOWN": "未识别链型",
}


def category_zh(code: str) -> str:
    return CATEGORY_ZH.get(code, code)


def severity_zh(code: str) -> str:
    return SEVERITY_ZH.get(code, code)


def tier_zh(code: str) -> str:
    return TIER_ZH.get(code, code)


def format_segmentation_line(label: str, analysis: ChainAnalysisV3) -> str:
    seg = analysis.segmentation
    chain_desc = CHAIN_TYPE_ZH.get(seg.chain_type, seg.chain_type)
    if not seg.segmented:
        reason = "；".join(seg.warnings) if seg.warnings else "未检出标准 IMGT 锚点"
        return f"{label}（{len(seg.sequence)} aa，{chain_desc}）：未切分 — {reason}"
    parts = [
        f"{name}={seg.region_seq(name)}({len(seg.region_seq(name))})"
        for name in ("CDR1", "CDR2", "CDR3")
    ]
    return f"{label}（{len(seg.sequence)} aa，{chain_desc}）：" + " | ".join(parts)


FLAG_BADGE_ZH = {
    "GREEN": "🟢 常规",
    "AMBER": "🟡 边缘",
    "RED": "🔴 红灯",
    "N/A": "-",
}

EXPOSURE_ZH = {
    "exposed": "表面暴露",
    "partial": "部分暴露",
    "buried": "内部埋藏",
}


def flag_badge_zh(code: str) -> str:
    return FLAG_BADGE_ZH.get(code, code)


def exposure_zh(code: str) -> str:
    return EXPOSURE_ZH.get(code, code)


def format_biophysics_summary(
    vh_analysis: Optional[ChainAnalysisV3],
    paired: Optional[PairedAntibodyAnalysisV3],
) -> str:
    if paired is not None:
        bp = paired.biophysics
        cl = assess_paired_v3(paired)
        return (
            f"配对 Fv（{bp.fv_length} aa）：MW = {bp.fv_mw_da / 1000:.2f} kDa ({bp.fv_mw_da:.0f} Da) | "
            f"ε₂₈₀ = {bp.fv_ext_coeff_280:.0f} M⁻¹cm⁻¹ | NanoDrop A280(0.1%) = {bp.fv_abs_01_percent:.3f}\n"
            f"理论 pI = {bp.fv_pi:.2f} | 净电荷(pH 7.4 / 6.0) = {bp.fv_net_charge_ph74:+.2f} / {bp.fv_net_charge_ph60:+.2f} | "
            f"FvCSP(pH 7.4) = {bp.fv_csp_ph74:+.2f}\n"
            f"IMGT CDR 总长 = {bp.total_cdr_length} aa（CDR-H3={bp.cdr_h3_length}, CDR-L3={bp.cdr_l3_length}） | "
            f"CDR 芳香族(F/W/Y) = {bp.cdr_aromatic_count} ({bp.cdr_aromatic_fraction:.1%}) | "
            f"CDR 净电荷 = {bp.cdr_net_charge_ph74:+.2f} | CDR GRAVY = {bp.cdr_gravy:+.3f}\n"
            f"{cl.summary_zh}"
        )
    if vh_analysis is not None:
        bp = vh_analysis.biophysics
        chem = (
            f"MW = {bp.mw_da / 1000:.2f} kDa ({bp.mw_da:.0f} Da) | "
            f"ε₂₈₀ = {bp.ext_coeff_280:.0f} M⁻¹cm⁻¹ | A280(0.1%) = {bp.abs_01_percent:.3f}"
        )
        if vh_analysis.segmentation.segmented:
            return (
                f"单链（{bp.length} aa，{CHAIN_TYPE_ZH.get(bp.chain_type, bp.chain_type)}）：{chem}\n"
                f"理论 pI = {bp.pi:.2f} | 净电荷(pH 7.4 / 6.0) = {bp.net_charge_ph74:+.2f} / {bp.net_charge_ph60:+.2f} | "
                f"GRAVY = {bp.gravy:+.3f}\n"
                f"IMGT CDR 总长 = {bp.cdr_length} aa（CDR3={bp.cdr3_length}） | "
                f"CDR 净电荷 = {bp.cdr_net_charge_ph74:+.2f} | CDR 芳香族占比 = {bp.cdr_aromatic_fraction:.1%} | "
                f"CDR GRAVY = {bp.cdr_gravy:+.3f}（填入 VL 可解锁完整 Fv 指标与 Jain 137 临床红绿灯）"
            )
        return (
            f"单链（{bp.length} aa）：{chem}\n"
            f"理论 pI = {bp.pi:.2f} | 净电荷(pH 7.4 / 6.0) = {bp.net_charge_ph74:+.2f} / {bp.net_charge_ph60:+.2f} | "
            f"GRAVY = {bp.gravy:+.3f}（未匹配 IMGT 锚点，无 CDR 细分指标）"
        )
    return "尚未运行抗体生信 v3 分析。"


def format_structure_summary(s3d: StructureAnalysis3D) -> str:
    hotspots = "、".join(
        f"{r.chain_id}:{r.aa}{r.pdb_resnum}({r.region}, SAP={r.sap_score:+.2f})"
        for r in s3d.top_sap_hotspots[:3]
    )
    lines = [
        f"结构文件：{s3d.source_name} | 自动检出链：VH={s3d.vh_pdb_chain or '-'} / VL={s3d.vl_pdb_chain or '-'} | "
        f"Fv 残基 {s3d.residue_count} aa（{s3d.atom_count} 重原子）",
        f"3D 表面疏水斑块（SAP, 5Å）：CDR 正 SAP 总和 = {s3d.cdr_positive_sap_sum:.2f} | "
        f"最强热点 = {s3d.cdr_max_sap_residue} ({s3d.cdr_max_sap:+.2f})",
        f"3D 表面电荷斑块（10Å）：CDR 最大正电斑块 = {s3d.cdr_max_pos_charge_patch:+.2f} | "
        f"最大负电斑块 = {s3d.cdr_min_neg_charge_patch:+.2f}",
        f"1D 风险 3D 过滤结果：表面暴露（高优先）{s3d.exposed_liability_count} 项 | "
        f"内部埋藏（疑似 1D 假阳性）{s3d.buried_liability_count} 项 | Top 疏水热点：{hotspots}",
    ]
    if s3d.warnings:
        lines.append("提示：" + "；".join(s3d.warnings))
    return "\n".join(lines)


def run_v3_single_or_paired(
    vh_seq: str,
    vl_seq: str,
) -> Tuple[Optional[ChainAnalysisV3], Optional[PairedAntibodyAnalysisV3], List[LiabilityHit]]:
    vh = str(vh_seq or "").strip().upper()
    vl = str(vl_seq or "").strip().upper()
    if not vh:
        return None, None, []
    if vl:
        paired = analyze_antibody_v3(vh, vl)
        return paired.vh, paired, list(paired.all_liabilities)
    single = analyze_chain_v3(vh, chain_label="VH")
    return single, None, list(single.liabilities)


def actionable_liabilities(chain_analysis: ChainAnalysisV3) -> List[LiabilityHit]:
    """Return high/medium liabilities sorted with CDR sites first for de-risking selection."""
    hits = [h for h in chain_analysis.liabilities if h.severity in ("high", "medium")]
    hits.sort(key=lambda h: (not h.in_cdr, h.severity != "high", h.start))
    return hits


def format_liability_choice(hit: LiabilityHit) -> str:
    pos = f"{hit.start}-{hit.end}" if hit.end != hit.start else str(hit.start)
    return f"{hit.motif}@{pos} [{hit.region}] {category_zh(hit.category)}（{severity_zh(hit.severity)}）"


def build_v3_case_snapshot(
    vh_analysis: Optional[ChainAnalysisV3],
    paired: Optional[PairedAntibodyAnalysisV3],
    hits: List[LiabilityHit],
) -> Optional[dict]:
    """Build a compact, privacy-safe v3 snapshot for case records and reports (no raw sequences)."""
    if vh_analysis is None:
        return None

    def _cdr_lengths(an: Optional[ChainAnalysisV3]) -> dict:
        if an is None or not an.segmentation.segmented:
            return {}
        return {
            name: len(an.segmentation.region_seq(name))
            for name in ("CDR1", "CDR2", "CDR3")
        }

    vl_an = paired.vl if paired is not None else None
    liab_rows = []
    for hit in hits:
        pos = f"{hit.start}-{hit.end}" if hit.end != hit.start else str(hit.start)
        liab_rows.append({
            "chain": hit.chain,
            "position": pos,
            "motif": hit.motif,
            "category": category_zh(hit.category),
            "region": hit.region,
            "severity": severity_zh(hit.severity),
        })

    return {
        "paired": paired is not None,
        "vh_chain_type": CHAIN_TYPE_ZH.get(vh_analysis.segmentation.chain_type, vh_analysis.segmentation.chain_type),
        "vh_segmented": bool(vh_analysis.segmentation.segmented),
        "vh_cdr_lengths": _cdr_lengths(vh_analysis),
        "vl_chain_type": (
            CHAIN_TYPE_ZH.get(vl_an.segmentation.chain_type, vl_an.segmentation.chain_type)
            if vl_an is not None else ""
        ),
        "vl_segmented": bool(vl_an.segmentation.segmented) if vl_an is not None else False,
        "vl_cdr_lengths": _cdr_lengths(vl_an),
        "biophysics_summary": format_biophysics_summary(vh_analysis, paired),
        "liabilities": liab_rows,
    }
