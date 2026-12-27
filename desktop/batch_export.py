from __future__ import annotations

from pathlib import Path

import pandas as pd

from desktop.batch_adapter import BatchResult


EXPORT_COLUMNS = [
    "antibody_id", "VH_length", "VL_length", "risk_score", "risk_level",
    "total_sites", "CDR_sites", "PTM_sites", "liability_sites",
    "analysis_status", "warnings", "rule_version",
]


def summary_frame(result: BatchResult) -> pd.DataFrame:
    rows = []
    for record in result.records:
        rows.append({
            "antibody_id": record.antibody_id,
            "VH_length": record.vh_length or None,
            "VL_length": record.vl_length or None,
            "risk_score": None if pd.isna(record.risk_score) else record.risk_score,
            "risk_level": record.risk_level,
            "total_sites": record.total_sites,
            "CDR_sites": record.cdr_sites,
            "PTM_sites": record.ptm_sites,
            "liability_sites": record.liability_sites,
            "analysis_status": record.status,
            "warnings": "; ".join(record.warnings),
            "rule_version": record.rule_version,
        })
    return pd.DataFrame(rows, columns=EXPORT_COLUMNS)


def write_summary_csv(result: BatchResult, path) -> None:
    summary_frame(result).to_csv(Path(path), index=False)


def write_summary_xlsx(result: BatchResult, path) -> None:
    with pd.ExcelWriter(Path(path), engine="openpyxl") as writer:
        summary_frame(result).to_excel(writer, index=False, sheet_name="Batch Summary")


def write_template(path) -> None:
    pd.DataFrame(columns=["antibody_id", "VH", "VL"]).to_excel(Path(path), index=False, sheet_name="Antibody Input")


V3_SCREENING_COLUMNS = [
    "antibody_id", "clonotype_id", "family_size", "is_representative", "exact_duplicate_of",
    "clinical_flag", "hard_red_flags", "cdr_h3", "cdr_h3_length",
    "fv_mw_kda", "fv_ext_coeff_280", "fv_a280_01", "fv_pi",
    "fv_net_charge_ph60", "fv_csp_ph74", "cdr_aromatic_count",
    "v3_cdr_high_count", "rule_score", "analysis_status", "VH", "VL",
]


def v3_screening_frame(result: BatchResult) -> pd.DataFrame:
    rows = []
    for r in result.records:
        rows.append({
            "antibody_id": r.antibody_id,
            "clonotype_id": r.clonotype_id,
            "family_size": r.family_size,
            "is_representative": r.is_representative,
            "exact_duplicate_of": r.exact_duplicate_of,
            "clinical_flag": r.clinical_flag,
            "hard_red_flags": r.hard_red_flags,
            "cdr_h3": r.cdr_h3,
            "cdr_h3_length": r.cdr_h3_length or None,
            "fv_mw_kda": None if pd.isna(r.fv_mw_kda) else r.fv_mw_kda,
            "fv_ext_coeff_280": None if pd.isna(r.fv_ext_coeff_280) else r.fv_ext_coeff_280,
            "fv_a280_01": None if pd.isna(r.fv_a280_01) else r.fv_a280_01,
            "fv_pi": None if pd.isna(r.fv_pi) else r.fv_pi,
            "fv_net_charge_ph60": None if pd.isna(r.fv_net_charge_ph60) else r.fv_net_charge_ph60,
            "fv_csp_ph74": None if pd.isna(r.fv_csp_ph74) else r.fv_csp_ph74,
            "cdr_aromatic_count": r.cdr_aromatic_count,
            "v3_cdr_high_count": r.v3_cdr_high_count,
            "rule_score": None if pd.isna(r.risk_score) else r.risk_score,
            "analysis_status": r.status,
            "VH": r.vh_sequence,
            "VL": r.vl_sequence,
        })
    return pd.DataFrame(rows, columns=V3_SCREENING_COLUMNS)


def write_v3_screening_xlsx(df: pd.DataFrame, path) -> None:
    with pd.ExcelWriter(Path(path), engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="v3_Screening_Leads")
