"""Multi-point combinatorial antibody mutation evaluation & zero-error synthesis order export.

Addresses wet-lab Pain Point 4:
  - Evaluates single OR multi-point mutations (e.g. 'N55S, D102E' or 'N55S+M83L')
    using antibody_bio v3 (IMGT-aware liabilities, biophysics, MW, e280, clinical
    traffic lights) + optional ESM2 joint LLR.
  - Generates a zero-error Gene Synthesis / Mutagenesis Order Sheet (FASTA + Excel)
    with explicit WT -> Mutant residue verification so researchers never ship a
    mis-indexed sequence to a synthesis vendor.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from .clinical_ref import ClinicalAssessment, assess_paired_v3
from .liabilities import ChainAnalysisV3, LiabilityHit, analyze_antibody_v3, analyze_chain_v3
from .mutation_scoring import (
    ESM2MutationScorer,
    ParsedMutation,
    apply_mutations,
    classify_llr,
    parse_mutations,
)


@dataclass(frozen=True)
class ComboMutationResult:
    name: str
    chain: str                       # "VH" or "VL"
    mutations: Tuple[str, ...]
    original_sequence: str
    mutant_sequence: str
    partner_sequence: str
    removed_liabilities: Tuple[str, ...]
    added_liabilities: Tuple[str, ...]
    delta_pi: float
    delta_net_charge_ph74: float
    delta_gravy: float
    mutant_mw_da: float
    mutant_ext_coeff_280: float
    mutant_abs_01: float
    clinical_flag_before: str        # "GREEN" | "AMBER" | "RED" | "N/A"
    clinical_flag_after: str         # "GREEN" | "AMBER" | "RED" | "N/A"
    esm2_llr: Optional[float] = None
    esm2_tier: str = ""
    diff_verification: str = ""      # Exact verified diffs, e.g. "55:N->S; 102:D->E"

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _liab_key(h: LiabilityHit) -> Tuple[str, str, int, int]:
    return (h.category, h.motif, h.start, h.end)


def _liab_label(h: LiabilityHit) -> str:
    pos = f"{h.start}-{h.end}" if h.end != h.start else str(h.start)
    return f"[{h.chain}] {h.category}:{h.motif}@{pos}({h.region})"


def verify_sequence_diffs(wt_seq: str, mut_seq: str) -> str:
    """Independently verify exact 1-based differences between WT and mutant sequence."""
    if len(wt_seq) != len(mut_seq):
        return f"LENGTH_CHANGED({len(wt_seq)}->{len(mut_seq)})"
    diffs = [f"{i + 1}:{a}->{b}" for i, (a, b) in enumerate(zip(wt_seq, mut_seq)) if a != b]
    return "; ".join(diffs) if diffs else "NO_CHANGE"


def evaluate_combo_mutation(
    wt_sequence: str,
    mutation_spec: str,
    *,
    chain: str = "VH",
    partner_sequence: str = "",
    name: str = "",
    esm_scorer: Optional[ESM2MutationScorer] = None,
) -> ComboMutationResult:
    """Evaluate a single- or multi-point mutation under antibody_bio v3 + optional ESM2 LLR."""
    wt = str(wt_sequence or "").strip().upper()
    partner = str(partner_sequence or "").strip().upper()
    parsed: Tuple[ParsedMutation, ...] = parse_mutations(mutation_spec, wt)
    mut_seq = apply_mutations(wt, parsed)
    mut_labels = tuple(m.label for m in parsed)
    variant_name = name.strip() or f"{chain}_{'_'.join(mut_labels)}"

    wt_an: ChainAnalysisV3 = analyze_chain_v3(wt, chain_label=chain)
    mut_an: ChainAnalysisV3 = analyze_chain_v3(mut_seq, chain_label=chain)

    wt_map = {_liab_key(h): h for h in wt_an.liabilities}
    mut_map = {_liab_key(h): h for h in mut_an.liabilities}
    removed = tuple(_liab_label(wt_map[k]) for k in wt_map if k not in mut_map)
    added = tuple(_liab_label(mut_map[k]) for k in mut_map if k not in wt_map)

    flag_before = "N/A"
    flag_after = "N/A"
    if partner:
        vh_wt, vl_wt = (wt, partner) if chain == "VH" else (partner, wt)
        vh_m, vl_m = (mut_seq, partner) if chain == "VH" else (partner, mut_seq)
        a_before: ClinicalAssessment = assess_paired_v3(analyze_antibody_v3(vh_wt, vl_wt))
        a_after: ClinicalAssessment = assess_paired_v3(analyze_antibody_v3(vh_m, vl_m))
        flag_before = a_before.overall_flag
        flag_after = a_after.overall_flag

    llr_val: Optional[float] = None
    llr_tier = ""
    if esm_scorer is not None:
        sc = esm_scorer.score_mutation(wt, ",".join(mut_labels))
        llr_val = sc.total_llr
        llr_tier = classify_llr(sc.total_llr)

    return ComboMutationResult(
        name=variant_name,
        chain=chain,
        mutations=mut_labels,
        original_sequence=wt,
        mutant_sequence=mut_seq,
        partner_sequence=partner,
        removed_liabilities=removed,
        added_liabilities=added,
        delta_pi=round(mut_an.biophysics.pi - wt_an.biophysics.pi, 3),
        delta_net_charge_ph74=round(mut_an.biophysics.net_charge_ph74 - wt_an.biophysics.net_charge_ph74, 3),
        delta_gravy=round(mut_an.biophysics.gravy - wt_an.biophysics.gravy, 4),
        mutant_mw_da=mut_an.biophysics.mw_da,
        mutant_ext_coeff_280=mut_an.biophysics.ext_coeff_280,
        mutant_abs_01=mut_an.biophysics.abs_01_percent,
        clinical_flag_before=flag_before,
        clinical_flag_after=flag_after,
        esm2_llr=llr_val,
        esm2_tier=llr_tier,
        diff_verification=verify_sequence_diffs(wt, mut_seq),
    )


def export_synthesis_fasta(
    antibody_id: str,
    candidates: Sequence[ComboMutationResult],
    path: str | Path,
) -> Path:
    """Export WT + selected candidate mutants to a synthesis-ready FASTA file."""
    target = Path(path)
    base_id = (antibody_id or "Antibody").strip()
    lines: List[str] = []
    if candidates:
        first = candidates[0]
        lines.append(f">{base_id}_WT|{first.chain}|len={len(first.original_sequence)}")
        lines.append(first.original_sequence)
        if first.partner_sequence:
            p_chain = "VL" if first.chain == "VH" else "VH"
            lines.append(f">{base_id}_WT|{p_chain}|len={len(first.partner_sequence)}")
            lines.append(first.partner_sequence)
    for c in candidates:
        mut_str = "+".join(c.mutations)
        header = f">{base_id}_{mut_str}|{c.chain}|diffs={c.diff_verification}|len={len(c.mutant_sequence)}"
        if c.esm2_llr is not None:
            header += f"|ESM2_LLR={c.esm2_llr:+.3f}"
        lines.append(header)
        lines.append(c.mutant_sequence)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def export_synthesis_xlsx(
    antibody_id: str,
    candidates: Sequence[ComboMutationResult],
    path: str | Path,
) -> Path:
    """Export a zero-error Gene Synthesis / Mutagenesis Order Sheet (.xlsx)."""
    target = Path(path)
    base_id = (antibody_id or "Antibody").strip()
    rows: List[Dict[str, object]] = []
    if candidates:
        first = candidates[0]
        wt_an = analyze_chain_v3(first.original_sequence, chain_label=first.chain)
        rows.append({
            "Clone_Name": f"{base_id}_WT",
            "Chain": first.chain,
            "Mutations": "WT",
            "Verified_Diffs_vs_WT": "WT_BASELINE",
            "Seq_Length": len(first.original_sequence),
            "MW_Da": wt_an.biophysics.mw_da,
            "ExtCoeff_280_M-1cm-1": wt_an.biophysics.ext_coeff_280,
            "A280_0.1%_NanoDrop": wt_an.biophysics.abs_01_percent,
            "Delta_pI": 0.0,
            "Delta_Charge_pH74": 0.0,
            "Clinical_Flag": first.clinical_flag_before,
            "ESM2_LLR": None,
            "Removed_Liabilities": "",
            "Added_Liabilities": "",
            "Amino_Acid_Sequence": first.original_sequence,
        })
    for c in candidates:
        rows.append({
            "Clone_Name": f"{base_id}_{'+'.join(c.mutations)}",
            "Chain": c.chain,
            "Mutations": ", ".join(c.mutations),
            "Verified_Diffs_vs_WT": c.diff_verification,
            "Seq_Length": len(c.mutant_sequence),
            "MW_Da": c.mutant_mw_da,
            "ExtCoeff_280_M-1cm-1": c.mutant_ext_coeff_280,
            "A280_0.1%_NanoDrop": c.mutant_abs_01,
            "Delta_pI": c.delta_pi,
            "Delta_Charge_pH74": c.delta_net_charge_ph74,
            "Clinical_Flag": c.clinical_flag_after,
            "ESM2_LLR": c.esm2_llr,
            "Removed_Liabilities": "; ".join(c.removed_liabilities),
            "Added_Liabilities": "; ".join(c.added_liabilities),
            "Amino_Acid_Sequence": c.mutant_sequence,
        })
    df = pd.DataFrame(rows)
    with pd.ExcelWriter(target, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Synthesis_Order")
    return target
