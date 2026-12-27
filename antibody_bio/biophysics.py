"""Deterministic antibody biophysical descriptors (pure Python, zero black-box ML).

Implements textbook biochemical calculations widely used in antibody
developability assessment (TAP / Sharma et al. PNAS 2014 / Raybould et al.
PNAS 2019):
  - Theoretical isoelectric point (pI) via Henderson-Hasselbalch bisection
  - Net charge at physiological pH 7.4 and formulation pH 6.0
  - CDR charge balance (positive K+R, negative D+E, net charge, local patch proxy)
  - Fv Charge Symmetry Parameter (FvCSP = q_VH * q_VL)
  - Hydrophobicity (Kyte-Doolittle GRAVY, CDR aromatic F/W/Y fraction,
    and 5-aa sliding-window hydrophobic patch proxy)
  - Canonical CDR-H3 / total CDR loop lengths
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, Optional

from .numbering import ChainSegmentation

# ExPASy / Bjellqvist pKa values (standard protein pI table)
PKA_NTERM = 7.50
PKA_CTERM = 3.55
PKA_POS = {"K": 10.00, "R": 12.00, "H": 5.98}
PKA_NEG = {"D": 4.05, "E": 4.45, "C": 9.00, "Y": 10.00}

# Kyte-Doolittle hydropathy scale (1982)
KYTE_DOOLITTLE: Dict[str, float] = {
    "I": 4.5, "V": 4.2, "L": 3.8, "F": 2.8, "C": 2.5,
    "M": 1.9, "A": 1.8, "G": -0.4, "T": -0.7, "S": -0.8,
    "W": -0.9, "Y": -1.3, "P": -1.6, "H": -3.2, "E": -3.5,
    "Q": -3.5, "D": -3.5, "N": -3.5, "K": -3.9, "R": -4.5,
}

AROMATIC_AA = frozenset("FWY")
HYDROPHOBIC_AA = frozenset("AILMFVWY")

# Average isotopic residue masses (Da, ExPASy ProtParam standard, dehydrated)
RESIDUE_MASS_DA: Dict[str, float] = {
    "A": 71.0788, "R": 156.1875, "N": 114.1038, "D": 115.0886, "C": 103.1388,
    "E": 129.1155, "Q": 128.1307, "G": 57.0519,  "H": 137.1411, "I": 113.1594,
    "L": 113.1594, "K": 128.1741, "M": 131.1926, "F": 147.1766, "P": 97.1167,
    "S": 87.0782,  "T": 101.1051, "W": 186.2132, "Y": 163.1760, "V": 99.1326,
}
WATER_MASS_DA = 18.01528
DISULFIDE_H2_MASS_DA = 2.01588


def molecular_weight(sequence: str, *, disulfide_bonds: int = 0) -> float:
    """Theoretical average molecular weight in Daltons (ExPASy ProtParam formula)."""
    seq = str(sequence or "").strip().upper()
    if not seq:
        return float("nan")
    mass = sum(RESIDUE_MASS_DA[aa] for aa in seq if aa in RESIDUE_MASS_DA) + WATER_MASS_DA
    if disulfide_bonds > 0:
        mass -= disulfide_bonds * DISULFIDE_H2_MASS_DA
    return round(mass, 2)


def extinction_coefficient_280(sequence: str, *, disulfide_bonds: int = 0) -> float:
    """Molar extinction coefficient at 280 nm in water (Pace et al., 1995; M^-1 cm^-1).

    Matches ExPASy ProtParam / NanoDrop standard:
        eps_280 = n_W * 5500 + n_Y * 1490 + n_disulfide_bonds * 125
    """
    seq = str(sequence or "").strip().upper()
    if not seq:
        return 0.0
    n_w = seq.count("W")
    n_y = seq.count("Y")
    n_ss = min(max(0, int(disulfide_bonds)), seq.count("C") // 2)
    return float(n_w * 5500 + n_y * 1490 + n_ss * 125)


def abs_01_percent_280(sequence: str, *, disulfide_bonds: int = 0) -> float:
    """Absorbance of a 0.1% (1 mg/mL) solution at 280 nm (L g^-1 cm^-1) for NanoDrop."""
    mw = molecular_weight(sequence, disulfide_bonds=disulfide_bonds)
    if not mw or mw != mw:
        return float("nan")
    eps = extinction_coefficient_280(sequence, disulfide_bonds=disulfide_bonds)
    return round(eps / mw, 3)


def net_charge(sequence: str, ph: float = 7.4, *, include_termini: bool = True, disulfide_cys: int = 0) -> float:
    """Calculate net electrical charge of a peptide/domain at a given pH.

    Args:
        sequence: Uppercase canonical amino acid sequence.
        ph: Solution pH (e.g. 7.4 physiological, 6.0 typical mAb formulation).
        include_termini: Include N- and C-terminal ionizable groups (False for
            internal fragments such as concatenated CDR loops).
        disulfide_cys: Number of oxidized disulfide-bonded cysteines to exclude
            from free thiol ionization (typically 2 per canonical V-domain).
    """
    seq = str(sequence or "").strip().upper()
    if not seq:
        return 0.0

    charge = 0.0
    if include_termini:
        charge += 1.0 / (1.0 + 10.0 ** (ph - PKA_NTERM))
        charge -= 1.0 / (1.0 + 10.0 ** (PKA_CTERM - ph))

    for aa, pka in PKA_POS.items():
        cnt = seq.count(aa)
        if cnt:
            charge += cnt / (1.0 + 10.0 ** (ph - pka))

    for aa, pka in PKA_NEG.items():
        cnt = seq.count(aa)
        if aa == "C" and disulfide_cys > 0:
            cnt = max(0, cnt - disulfide_cys)
        if cnt:
            charge -= cnt / (1.0 + 10.0 ** (pka - ph))

    return charge


def isoelectric_point(sequence: str, *, include_termini: bool = True, disulfide_cys: int = 0) -> float:
    """Compute theoretical pI by bisection (charge(pI) == 0)."""
    seq = str(sequence or "").strip().upper()
    if not seq:
        return float("nan")
    lo, hi = 0.0, 14.0
    for _ in range(44):
        mid = 0.5 * (lo + hi)
        if net_charge(seq, mid, include_termini=include_termini, disulfide_cys=disulfide_cys) > 0.0:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 3)


def gravy(sequence: str) -> float:
    """Grand Average of Hydropathy (Kyte-Doolittle)."""
    seq = str(sequence or "").strip().upper()
    if not seq:
        return float("nan")
    vals = [KYTE_DOOLITTLE[aa] for aa in seq if aa in KYTE_DOOLITTLE]
    return sum(vals) / len(vals) if vals else float("nan")


def max_window_hydrophobicity(sequence: str, window: int = 5) -> float:
    """Maximum mean Kyte-Doolittle hydropathy over a sliding window."""
    seq = str(sequence or "").strip().upper()
    if not seq:
        return float("nan")
    if len(seq) < window:
        return gravy(seq)
    scores = [KYTE_DOOLITTLE.get(aa, 0.0) for aa in seq]
    best = -1e9
    for i in range(len(scores) - window + 1):
        val = sum(scores[i : i + window]) / window
        if val > best:
            best = val
    return best


def max_window_positive_charge(sequence: str, window: int = 5) -> int:
    """Maximum count of positively charged residues (K + R) in a sliding window."""
    seq = str(sequence or "").strip().upper()
    if not seq:
        return 0
    if len(seq) < window:
        return sum(1 for aa in seq if aa in "KR")
    return max(
        sum(1 for aa in seq[i : i + window] if aa in "KR")
        for i in range(len(seq) - window + 1)
    )


def aromatic_fraction(sequence: str) -> float:
    """Fraction of aromatic residues (F, W, Y), associated with HIC & polyreactivity."""
    seq = str(sequence or "").strip().upper()
    if not seq:
        return float("nan")
    return sum(1 for aa in seq if aa in AROMATIC_AA) / len(seq)


@dataclass(frozen=True)
class ChainBiophysics:
    chain_type: str
    length: int
    pi: float
    net_charge_ph74: float
    net_charge_ph60: float
    gravy: float
    cdr_length: int
    cdr3_length: int
    cdr_net_charge_ph74: float
    cdr_pos_count: int
    cdr_neg_count: int
    cdr_gravy: float
    cdr_aromatic_fraction: float
    cdr_max_hydro_patch5: float
    cdr_max_pos_patch5: int
    mw_da: float = 0.0
    ext_coeff_280: float = 0.0
    abs_01_percent: float = 0.0

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class PairedFvBiophysics:
    """Biophysical profile for a paired VH + VL antibody Fv."""

    fv_length: int
    fv_pi: float
    fv_net_charge_ph74: float
    fv_net_charge_ph60: float
    fv_csp_ph74: float              # Sharma et al. FvCSP = q_VH * q_VL at pH 7.4
    fv_csp_ph60: float              # Formulation pH 6.0 charge symmetry product
    fv_charge_diff_ph74: float      # |q_VH - q_VL| at pH 7.4
    fv_gravy: float
    total_cdr_length: int
    cdr_h3_length: int
    cdr_l3_length: int
    cdr_net_charge_ph74: float
    cdr_pos_count: int
    cdr_neg_count: int
    cdr_gravy: float
    cdr_aromatic_fraction: float
    cdr_aromatic_count: int
    cdr_max_hydro_patch5: float
    cdr_max_pos_patch5: int
    vh: ChainBiophysics
    vl: ChainBiophysics
    fv_mw_da: float = 0.0
    fv_ext_coeff_280: float = 0.0
    fv_abs_01_percent: float = 0.0

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def compute_chain_biophysics(seg: ChainSegmentation) -> ChainBiophysics:
    """Compute biophysical properties for a single segmented V-domain."""
    seq = seg.sequence
    disulfide = 2 if seg.segmented else 0
    n_ss = 1 if seg.segmented else 0
    cdrs = [seg.region_seq("CDR1"), seg.region_seq("CDR2"), seg.region_seq("CDR3")]
    cdr_concat = "".join(cdrs)
    cdr3 = seg.region_seq("CDR3")

    if cdr_concat:
        cdr_q74 = round(net_charge(cdr_concat, 7.4, include_termini=False), 3)
        cdr_pos = sum(1 for aa in cdr_concat if aa in "KR")
        cdr_neg = sum(1 for aa in cdr_concat if aa in "DE")
        cdr_grv = round(gravy(cdr_concat), 4)
        cdr_aro = round(aromatic_fraction(cdr_concat), 4)
        cdr_hydro5 = round(max(max_window_hydrophobicity(c, 5) for c in cdrs if c), 4)
        cdr_pos5 = max(max_window_positive_charge(c, 5) for c in cdrs if c)
    else:
        cdr_q74 = float("nan")
        cdr_pos = 0
        cdr_neg = 0
        cdr_grv = float("nan")
        cdr_aro = float("nan")
        cdr_hydro5 = float("nan")
        cdr_pos5 = 0

    mw = molecular_weight(seq, disulfide_bonds=n_ss)
    eps = extinction_coefficient_280(seq, disulfide_bonds=n_ss)
    a01 = round(eps / mw, 3) if mw and mw == mw else float("nan")

    return ChainBiophysics(
        chain_type=seg.chain_type,
        length=len(seq),
        pi=isoelectric_point(seq, include_termini=True, disulfide_cys=disulfide),
        net_charge_ph74=round(net_charge(seq, 7.4, include_termini=True, disulfide_cys=disulfide), 3),
        net_charge_ph60=round(net_charge(seq, 6.0, include_termini=True, disulfide_cys=disulfide), 3),
        gravy=round(gravy(seq), 4),
        cdr_length=len(cdr_concat),
        cdr3_length=len(cdr3),
        cdr_net_charge_ph74=cdr_q74,
        cdr_pos_count=cdr_pos,
        cdr_neg_count=cdr_neg,
        cdr_gravy=cdr_grv,
        cdr_aromatic_fraction=cdr_aro,
        cdr_max_hydro_patch5=cdr_hydro5,
        cdr_max_pos_patch5=cdr_pos5,
        mw_da=mw,
        ext_coeff_280=eps,
        abs_01_percent=a01,
    )


def compute_paired_biophysics(vh_seg: ChainSegmentation, vl_seg: ChainSegmentation) -> PairedFvBiophysics:
    """Compute paired VH/VL Fv biophysical profile (two separate polypeptide termini)."""
    vh_bp = compute_chain_biophysics(vh_seg)
    vl_bp = compute_chain_biophysics(vl_seg)

    vh_dis = 2 if vh_seg.segmented else 0
    vl_dis = 2 if vl_seg.segmented else 0

    # Paired Fv pI solves q_VH(pH) + q_VL(pH) == 0 (preserving 2 N-termini & 2 C-termini)
    lo, hi = 0.0, 14.0
    for _ in range(44):
        mid = 0.5 * (lo + hi)
        q_pair = (
            net_charge(vh_seg.sequence, mid, include_termini=True, disulfide_cys=vh_dis)
            + net_charge(vl_seg.sequence, mid, include_termini=True, disulfide_cys=vl_dis)
        )
        if q_pair > 0.0:
            lo = mid
        else:
            hi = mid
    fv_pi = round(0.5 * (lo + hi), 3)

    fv_q74 = round(vh_bp.net_charge_ph74 + vl_bp.net_charge_ph74, 3)
    fv_q60 = round(vh_bp.net_charge_ph60 + vl_bp.net_charge_ph60, 3)
    fv_csp74 = round(vh_bp.net_charge_ph74 * vl_bp.net_charge_ph74, 3)
    fv_csp60 = round(vh_bp.net_charge_ph60 * vl_bp.net_charge_ph60, 3)
    fv_diff74 = round(abs(vh_bp.net_charge_ph74 - vl_bp.net_charge_ph74), 3)

    fv_seq = vh_seg.sequence + vl_seg.sequence
    all_cdrs = [
        vh_seg.region_seq("CDR1"), vh_seg.region_seq("CDR2"), vh_seg.region_seq("CDR3"),
        vl_seg.region_seq("CDR1"), vl_seg.region_seq("CDR2"), vl_seg.region_seq("CDR3"),
    ]
    cdr_concat = "".join(all_cdrs)

    if cdr_concat:
        cdr_q74 = round(net_charge(cdr_concat, 7.4, include_termini=False), 3)
        cdr_pos = sum(1 for aa in cdr_concat if aa in "KR")
        cdr_neg = sum(1 for aa in cdr_concat if aa in "DE")
        cdr_grv = round(gravy(cdr_concat), 4)
        cdr_aro_cnt = sum(1 for aa in cdr_concat if aa in AROMATIC_AA)
        cdr_aro_frac = round(cdr_aro_cnt / len(cdr_concat), 4)
        cdr_hydro5 = round(max(max_window_hydrophobicity(c, 5) for c in all_cdrs if c), 4)
        cdr_pos5 = max(max_window_positive_charge(c, 5) for c in all_cdrs if c)
    else:
        cdr_q74 = float("nan")
        cdr_pos = 0
        cdr_neg = 0
        cdr_grv = float("nan")
        cdr_aro_cnt = 0
        cdr_aro_frac = float("nan")
        cdr_hydro5 = float("nan")
        cdr_pos5 = 0

    fv_mw = round(vh_bp.mw_da + vl_bp.mw_da, 2)
    fv_eps = round(vh_bp.ext_coeff_280 + vl_bp.ext_coeff_280, 1)
    fv_a01 = round(fv_eps / fv_mw, 3) if fv_mw and fv_mw == fv_mw else float("nan")

    return PairedFvBiophysics(
        fv_length=len(fv_seq),
        fv_pi=fv_pi,
        fv_net_charge_ph74=fv_q74,
        fv_net_charge_ph60=fv_q60,
        fv_csp_ph74=fv_csp74,
        fv_csp_ph60=fv_csp60,
        fv_charge_diff_ph74=fv_diff74,
        fv_gravy=round(gravy(fv_seq), 4),
        total_cdr_length=len(cdr_concat),
        cdr_h3_length=vh_bp.cdr3_length,
        cdr_l3_length=vl_bp.cdr3_length,
        cdr_net_charge_ph74=cdr_q74,
        cdr_pos_count=cdr_pos,
        cdr_neg_count=cdr_neg,
        cdr_gravy=cdr_grv,
        cdr_aromatic_fraction=cdr_aro_frac,
        cdr_aromatic_count=cdr_aro_cnt,
        cdr_max_hydro_patch5=cdr_hydro5,
        cdr_max_pos_patch5=cdr_pos5,
        vh=vh_bp,
        vl=vl_bp,
        fv_mw_da=fv_mw,
        fv_ext_coeff_280=fv_eps,
        fv_abs_01_percent=fv_a01,
    )
