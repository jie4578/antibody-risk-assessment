from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from antibody_bio import analyze_antibody_v3, analyze_chain_v3, assess_paired_v3, cluster_clonotypes
from batch_analysis import batch_analysis
from core import CURRENT_RULE_VERSION, analyze_sequence, normalize_sequence, validate_sequence
from input_parser import parse_fasta
from desktop.column_mapping import apply_mapping, infer_smart_mapping
from desktop.chain_inference import infer_chain


CDR_ARGS = (31, 35, 50, 65, 99, 110)
REQUIRED = {"antibody_id", "VH", "VL"}


@dataclass
class BatchRecord:
    antibody_id: str
    vh_length: int = 0
    vl_length: int = 0
    risk_score: float = float("nan")
    risk_level: str = "N/A"
    total_sites: int = 0
    cdr_sites: int = 0
    ptm_sites: int = 0
    liability_sites: int = 0
    status: str = "INVALID"
    warnings: list[str] = field(default_factory=list)
    risks: list = field(default_factory=list)
    vh_sequence: str = ""
    vl_sequence: str = ""
    rule_version: str = CURRENT_RULE_VERSION
    # antibody_bio v3 screening fields (IMGT + MW/e280 + Jain 137 traffic light + clonotype)
    clonotype_id: str = "未聚类"
    family_size: int = 0
    is_representative: bool = False
    exact_duplicate_of: str = ""
    cdr_h3: str = ""
    cdr_h3_length: int = 0
    fv_mw_kda: float = float("nan")
    fv_ext_coeff_280: float = float("nan")
    fv_a280_01: float = float("nan")
    fv_pi: float = float("nan")
    fv_net_charge_ph60: float = float("nan")
    fv_csp_ph74: float = float("nan")
    cdr_aromatic_count: int = 0
    v3_cdr_high_count: int = 0
    clinical_flag: str = "N/A"
    hard_red_flags: str = ""


@dataclass
class BatchResult:
    records: list[BatchRecord]
    source_name: str

    @property
    def loaded(self): return len(self.records)
    @property
    def success(self): return sum(r.status in {"SUCCESS", "WARNING"} for r in self.records)
    @property
    def partial(self): return sum(r.status == "PARTIAL" for r in self.records)
    @property
    def invalid(self): return sum(r.status == "INVALID" for r in self.records)


def _cell(value):
    if value is None: return ""
    try:
        if pd.isna(value): return ""
    except (TypeError, ValueError): pass
    return str(value).strip()


class MappingRequiredError(ValueError):
    pass


def input_mapping(source):
    path = Path(source)
    if path.suffix.lower() not in {".csv", ".xlsx"}: return None
    frame = pd.read_csv(path, nrows=100) if path.suffix.lower() == ".csv" else pd.read_excel(path, nrows=100)
    mapping, ambiguous = infer_smart_mapping(frame)
    return None if ambiguous else mapping


def fasta_requires_chain(source):
    path = Path(source)
    if path.suffix.lower() not in {".fasta", ".fa", ".faa"}: return False
    sequence = []; chainless = False
    for line in path.read_text(encoding="utf-8").splitlines() + [">__end__"]:
        if line.startswith(">"):
            if chainless and infer_chain("".join(sequence)).chain == "UNKNOWN": return True
            token = line[1:].strip().split()[0] if line != ">__end__" else ""
            label = token.rsplit("|", 1)[-1] if "|" in token else (token.rsplit("_", 1)[-1] if "_" in token else "")
            chainless = bool(line != ">__end__" and label.upper().replace("-", "_") not in {"VH", "H", "HC", "HEAVY", "HEAVY_CHAIN", "HEAVYCHAIN", "VL", "L", "LC", "LIGHT", "LIGHT_CHAIN", "LIGHTCHAIN"}); sequence = []
        elif chainless: sequence.append(line)
    return False


def _load_frame(path: Path, mapping=None) -> pd.DataFrame:
    if path.suffix.lower() == ".csv": df = pd.read_csv(path)
    elif path.suffix.lower() == ".xlsx": df = pd.read_excel(path)
    else: raise ValueError("Unsupported file type. Use CSV, XLSX, or FASTA.")
    if mapping is None:
        mapping, ambiguous = infer_smart_mapping(df)
        if ambiguous: raise MappingRequiredError("Please confirm column mapping")
    out = apply_mapping(df, mapping)
    out["antibody_id"] = out["antibody_id"].map(_cell)
    out["VH"] = out["VH"].map(lambda v: normalize_sequence(_cell(v)))
    out["VL"] = out["VL"].map(lambda v: normalize_sequence(_cell(v)))
    return out


def _smart_fasta(path: Path, chain=None) -> pd.DataFrame:
    content = path.read_text(encoding="utf-8"); lines = []; current_header = None; sequence_lines = []
    chain_aliases = {"VH": {"VH", "H", "HC", "HEAVY", "HEAVYCHAIN"}, "VL": {"VL", "L", "LC", "LIGHT", "LIGHTCHAIN"}}
    def flush():
        if current_header is None: return
        token = current_header[1:].strip().split()[0]; parts = token.split("|", 1)
        aid, label = (parts[0], parts[1]) if len(parts) == 2 else (token.rsplit("_", 1)[0], token.rsplit("_", 1)[1] if "_" in token else "")
        normalized = label.upper().replace("-", "_")
        selected = next((name for name, aliases in chain_aliases.items() if normalized in aliases), None)
        if selected is None:
            selected = chain or infer_chain("".join(sequence_lines)).chain
            if selected not in chain_aliases: raise MappingRequiredError("FASTA sequences without chain labels require VH or VL selection")
            aid = token
        lines.append(f">{aid}|{selected}"); lines.extend(sequence_lines)
    for line in content.splitlines():
        if line.startswith(">"):
            flush(); current_header = line; sequence_lines = []
        elif current_header is not None: sequence_lines.append(line)
    flush()
    return parse_fasta("\n".join(lines))


def _frame(path: Path, mapping=None, chain=None) -> pd.DataFrame:
    if path.suffix.lower() in {".fasta", ".fa", ".faa"}: return _smart_fasta(path, chain)
    return _load_frame(path, mapping)


def analyze_file(source, mapping=None, chain=None) -> BatchResult:
    path = Path(source)
    frame = _frame(path, mapping, chain)
    duplicate_counts = frame["antibody_id"].value_counts(dropna=False).to_dict()
    summary = batch_analysis(frame, *CDR_ARGS)
    records = []
    for index, row in frame.reset_index(drop=True).iterrows():
        sid = _cell(row.get("antibody_id"))
        warnings = []
        if not sid:
            sid = f"Unnamed-{index + 1:03d}"; warnings.append("Original antibody ID was blank")
        if duplicate_counts.get(_cell(row.get("antibody_id")), 0) > 1:
            warnings.append("Duplicate antibody ID")
        result_row = summary.iloc[index]
        vh = analyze_sequence(row["VH"], *CDR_ARGS) if row["VH"] else None
        vl = analyze_sequence(row["VL"], *CDR_ARGS) if row["VL"] else None
        risks = ([('VH', risk) for risk in vh.risks] if vh is not None else []) + ([('VL', risk) for risk in vl.risks] if vl is not None else [])
        risk_items = [risk for _, risk in risks]
        status = {"success": "SUCCESS", "partial_error": "PARTIAL", "error": "INVALID"}.get(result_row["analysis_status"], "INVALID")
        if status == "SUCCESS" and warnings: status = "WARNING"
        records.append(BatchRecord(sid, int(result_row["VH_length"]), int(result_row["VL_length"]), result_row["risk_score"], result_row["risk_level"], len(risk_items), sum(str(r.region).startswith("CDR") for r in risk_items), sum(r.category in {"N-糖基化", "O-糖基化"} for r in risk_items), sum(r.category not in {"N-糖基化", "O-糖基化"} for r in risk_items), status, warnings + ([result_row["warnings"]] if _cell(result_row["warnings"]) else []), risks, row["VH"], row["VL"]))
    records.sort(key=lambda r: (r.status == "INVALID", -(r.risk_score if pd.notna(r.risk_score) else float("-inf"))))

    # Populate antibody_bio v3 descriptors, Jain 137 clinical lights, and CDR-H3 clonotypes
    clono_inputs = []
    for idx, rec in enumerate(records):
        vh_ok = validate_sequence(rec.vh_sequence, allow_empty=False)[0]
        vl_ok = validate_sequence(rec.vl_sequence, allow_empty=False)[0]
        if vh_ok and vl_ok:
            paired = analyze_antibody_v3(rec.vh_sequence, rec.vl_sequence)
            bp = paired.biophysics
            cl = assess_paired_v3(paired)
            rec.cdr_h3 = paired.vh.segmentation.region_seq("CDR3")
            rec.cdr_h3_length = bp.cdr_h3_length
            rec.fv_mw_kda = round(bp.fv_mw_da / 1000.0, 2)
            rec.fv_ext_coeff_280 = bp.fv_ext_coeff_280
            rec.fv_a280_01 = bp.fv_abs_01_percent
            rec.fv_pi = bp.fv_pi
            rec.fv_net_charge_ph60 = bp.fv_net_charge_ph60
            rec.fv_csp_ph74 = bp.fv_csp_ph74
            rec.cdr_aromatic_count = bp.cdr_aromatic_count
            rec.v3_cdr_high_count = sum(1 for h in paired.all_liabilities if h.in_cdr and h.severity in ("high", "medium"))
            rec.clinical_flag = cl.overall_flag
            rec.hard_red_flags = "；".join(cl.hard_chemical_red_flags)
        elif vh_ok or vl_ok:
            seq = rec.vh_sequence if vh_ok else rec.vl_sequence
            label = "VH" if vh_ok else "VL"
            an = analyze_chain_v3(seq, chain_label=label)
            bp = an.biophysics
            if vh_ok:
                rec.cdr_h3 = an.segmentation.region_seq("CDR3")
                rec.cdr_h3_length = bp.cdr3_length
            rec.fv_mw_kda = round(bp.mw_da / 1000.0, 2)
            rec.fv_ext_coeff_280 = bp.ext_coeff_280
            rec.fv_a280_01 = bp.abs_01_percent
            rec.fv_pi = bp.pi
            rec.fv_net_charge_ph60 = bp.net_charge_ph60
            rec.v3_cdr_high_count = sum(1 for h in an.liabilities if h.in_cdr and h.severity in ("high", "medium"))
            hard = [f"{h.chain} {h.category}@{h.start}" for h in an.liabilities if h.category == "unpaired_cys" or (h.category == "n_glycosylation" and h.in_cdr)]
            if hard:
                rec.clinical_flag = "RED"
                rec.hard_red_flags = "；".join(hard)
        pair_key = f"{rec.vh_sequence}|{rec.vl_sequence}" if (vh_ok or vl_ok) else ""
        clono_inputs.append((str(idx), rec.antibody_id, rec.cdr_h3, pair_key))

    assignments = cluster_clonotypes(clono_inputs, identity_threshold=0.80)
    for idx, rec in enumerate(records):
        a = assignments.get(str(idx))
        if a is not None:
            rec.clonotype_id = a.clonotype_id
            rec.family_size = a.family_size
            rec.is_representative = a.is_representative
            rec.exact_duplicate_of = a.exact_duplicate_of

    return BatchResult(records, path.name)


def normalize_clone_id(value: object) -> str:
    """Fuzzy clone-ID normalization (e.g. 'Ab-01' == 'AB01') for merging wet-lab assay tables."""
    return "".join(ch for ch in str(value or "").strip().lower() if ch.isalnum())


def merge_assay_table(
    v3_df: pd.DataFrame,
    assay_path: str | Path,
    *,
    fuzzy_id: bool = True,
) -> tuple[pd.DataFrame, list[str], int]:
    """Merge an external wet-lab assay CSV/XLSX onto the v3 batch screening DataFrame.

    Returns (merged_df, new_numeric_columns, matched_row_count).
    """
    p = Path(assay_path)
    if p.suffix.lower() == ".csv":
        assay_df = pd.read_csv(p)
    elif p.suffix.lower() in (".xlsx", ".xls"):
        assay_df = pd.read_excel(p)
    else:
        raise ValueError("湿实验表征文件仅支持 CSV 或 XLSX 格式")
    if assay_df.empty:
        raise ValueError("湿实验表征文件为空")

    # Auto-detect ID column
    id_col = None
    for col in assay_df.columns:
        low = str(col).strip().lower()
        if low in ("antibody_id", "name", "clone_id", "clone", "id", "sample_id", "antibody"):
            id_col = col
            break
    if id_col is None:
        id_col = assay_df.columns[0]

    left = v3_df.copy()
    right = assay_df.copy()
    key_fn = normalize_clone_id if fuzzy_id else (lambda x: str(x or "").strip())
    left["_join_key"] = left["antibody_id"].map(key_fn)
    right["_join_key"] = right[id_col].map(key_fn)
    right = right[right["_join_key"] != ""].drop_duplicates(subset=["_join_key"], keep="first")

    # Avoid clashing with existing columns
    drop_cols = [c for c in right.columns if c == id_col or c in ("VH", "VL", "sequence", "_join_key")]
    keep_cols = [c for c in right.columns if c not in drop_cols]
    rename_map = {c: (f"assay_{c}" if c in left.columns else str(c)) for c in keep_cols}
    right_sub = right[["_join_key", *keep_cols]].rename(columns=rename_map)

    merged = left.merge(right_sub, on="_join_key", how="left")
    matched = int(merged[list(rename_map.values())].notna().any(axis=1).sum()) if rename_map else 0
    merged = merged.drop(columns=["_join_key"])

    numeric_cols: list[str] = []
    for col in rename_map.values():
        conv = pd.to_numeric(merged[col], errors="coerce")
        if int(conv.notna().sum()) >= 2:
            merged[col] = conv
            numeric_cols.append(col)
    return merged, numeric_cols, matched
