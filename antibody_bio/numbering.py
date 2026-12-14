"""Pure-Python IMGT conserved-anchor antibody numbering and CDR/FR segmentation.

Why this exists:
    Previously, the rule engine hardcoded CDR slices (31-35, 50-65, 99-110),
    which breaks on light chains and variable-length CDR-H3 loops. On native
    Windows, ANARCI/HMMER is painful to install, so this module uses the
    universally conserved immunoglobulin V-domain anchors (IMGT C23, W41, C104,
    and J-region W118/F118) to classify chain type (VH / VK / VL) and segment
    FR1-CDR1-FR2-CDR2-FR3-CDR3-FR4 cleanly with zero C-extension dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Optional, Tuple

VALID_AA = frozenset("ACDEFGHIKLMNPQRSTVWY")

# Canonical FR2 motifs immediately starting at IMGT W41 (human + murine/chimeric)
_VH_FR2_RE = re.compile(r"[WFY][VILAF][RKQ][QKRH][APSTNG]")
_VL_FR2_RE = re.compile(r"[WFY][YFLV][QHL][QKRSL][KRPGY]")
_VL_FR2_END_RE = re.compile(r"[LVMIAT][LIY]IY")

# Conserved FR3 landmarks for fine-tuning CDR2/FR3 boundary when indels occur
_VH_R75_RE = re.compile(r"[RK][FVALI][TSI][IVLM][STAD]")
_VL_FR3_GVP_RE = re.compile(r"G[VI][PSAE][SDNEAT][RK]FS")

# Conserved J-region motif starting at IMGT W118 / F118 (lookahead handles overlapping WGFGGG)
_J_PRIMARY_RE = re.compile(r"(?=([WFY]G[A-Z]G))")
_J_FALLBACK_RE = re.compile(r"(?=([WF][A-Z]{2}G[TS][A-Z][VI]))")


@dataclass(frozen=True)
class RegionSpan:
    """1-based inclusive start/end coordinates plus extracted subsequence."""

    name: str
    start: int  # 1-based inclusive
    end: int    # 1-based inclusive
    sequence: str

    @property
    def length(self) -> int:
        return len(self.sequence)


@dataclass(frozen=True)
class AnchorPositions:
    """0-based indices of the four canonical IMGT V-domain anchors."""

    c23: int
    w41: int
    c104: int
    j118: int


@dataclass(frozen=True)
class ChainSegmentation:
    """Result of automatic chain typing and IMGT-anchor CDR/FR segmentation."""

    sequence: str
    chain_type: str        # "VH", "VK", "VL", or "UNKNOWN"
    chain_family: str      # "HEAVY", "LIGHT", or "UNKNOWN"
    segmented: bool
    scheme: str            # "imgt_anchor"
    anchors: Optional[AnchorPositions]
    regions: Dict[str, RegionSpan]
    residue_regions: Tuple[str, ...]
    warnings: Tuple[str, ...] = ()

    def region_seq(self, name: str) -> str:
        span = self.regions.get(name)
        return span.sequence if span is not None else ""

    @property
    def all_cdr_sequence(self) -> str:
        return self.region_seq("CDR1") + self.region_seq("CDR2") + self.region_seq("CDR3")

    def region_at(self, pos_1based: int) -> str:
        idx = pos_1based - 1
        if 0 <= idx < len(self.residue_regions):
            return self.residue_regions[idx]
        return "UNSEGMENTED"


def _find_c23(seq: str) -> Optional[int]:
    """Locate conserved IMGT C23 near residues 17..28 (0-based 16..27)."""
    candidates = [i for i in range(16, min(28, len(seq))) if seq[i] == "C"]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    def score(idx: int) -> float:
        s = -abs(idx - 21.5) * 0.5
        if idx >= 1 and seq[idx - 1] in "STIVLM":
            s += 3.0
        if idx >= 2 and seq[idx - 2] in "LVITMS":
            s += 1.5
        if idx + 3 < len(seq) and seq[idx + 3] in "STGN":
            s += 1.5
        return s

    return max(candidates, key=score)


def _find_w41(seq: str, c23: int) -> Optional[int]:
    """Locate conserved IMGT W41 (rarely F/Y) ~11..24 residues after C23."""
    lo = c23 + 10
    hi = min(c23 + 26, len(seq) - 20)
    if lo >= hi:
        return None

    best_idx: Optional[int] = None
    best_score = -1e9
    for idx in range(lo, hi):
        aa = seq[idx]
        window = seq[idx : idx + 6]
        downstream = seq[idx : idx + 15]
        s = 0.0
        if aa == "W":
            s += 4.0
        elif aa in "FY":
            s += 1.5
        if _VH_FR2_RE.match(window):
            s += 6.0
        if _VL_FR2_RE.match(window):
            s += 6.0
        # Allow mutated W41 (e.g. H41 in engineered variants) if FR2 core motif is intact
        if len(window) >= 5 and window[2:5] in ("RQA", "KQA", "RQP", "KQR", "QQK", "QQR", "QQL"):
            s += 4.0
        # Conserved FR2 downstream helix/sheet core (~offset +8..+11 from W41)
        for tok in ("LEW", "LEI", "LDW"):
            pos_tok = downstream.find(tok)
            if 8 <= pos_tok <= 11:
                s += 4.0
                break
        if "PGK" in downstream or "PGQ" in downstream or "PGT" in downstream:
            s += 2.0
        if _VL_FR2_END_RE.search(downstream[10:15]):
            s += 2.5
        # Prefer canonical CDR1+FR2 spacing (c23 + 13..19)
        if c23 + 12 <= idx <= c23 + 20:
            s += 1.5
        if s > best_score:
            best_score = s
            best_idx = idx

    return best_idx if best_score >= 6.0 else None


def _find_j118(seq: str) -> Optional[int]:
    """Locate conserved IMGT W118/F118 in the J-region near the C-terminus."""
    start = max(0, len(seq) - 22)
    tail = seq[start:]
    matches = list(_J_PRIMARY_RE.finditer(tail))
    if matches:
        # Pick the match closest to typical FR4 length (10-11 aa before end)
        def score_match(m: re.Match[str]) -> float:
            pos = start + m.start()
            fr4_len = len(seq) - pos
            s = -abs(fr4_len - 10.5)
            if seq[pos] in "WF":
                s += 3.0
            if pos + 4 < len(seq) and seq[pos + 4] in "TS":
                s += 2.0
            return s

        best = max(matches, key=score_match)
        return start + best.start()

    # Fallback for somatic hypermutation in position 119 (e.g. olaratumab WDQGTLVTVSS)
    fb = list(_J_FALLBACK_RE.finditer(tail))
    if fb:
        return start + fb[-1].start()
    return None


def _find_c104(seq: str, w41: int, j118: int) -> Optional[int]:
    """Locate conserved IMGT C104 before CDR3, avoiding extra CDR3 cysteines."""
    lo = w41 + 42
    hi = min(j118 - 3, len(seq))
    if lo >= hi:
        return None
    candidates = [i for i in range(lo, hi) if seq[i] == "C"]
    if not candidates:
        return None

    def score(idx: int) -> float:
        s = 0.0
        # Canonical YYC / YFC / YHC / FYC motif immediately preceding C104
        if idx >= 1 and seq[idx - 1] in "YFH":
            s += 4.0
        if idx >= 2 and seq[idx - 2] in "YFH":
            s += 4.0
        if idx >= 6:
            pre = seq[idx - 6 : idx]
            if pre[0] in "DE" and pre[1] in "DTAGS":
                s += 2.5
            if pre[3] in "VAILMF":
                s += 1.5
        # Canonical W41 -> C104 distance is ~50..62 aa (VL ~51-55, VH ~55-61)
        dist = idx - w41
        if 48 <= dist <= 64:
            s += 3.0 - abs(dist - 56.0) * 0.1
        else:
            s -= abs(dist - 56.0) * 0.3
        # Slight penalty if another C is immediately before (e.g. seribantumab YYCC -> pick first C)
        if idx >= 1 and seq[idx - 1] == "C":
            s -= 5.0
        return s

    return max(candidates, key=score)


def _classify_chain(seq: str, anchors: AnchorPositions) -> Tuple[str, str]:
    """Classify variable domain into (chain_type, chain_family)."""
    fr2 = seq[anchors.w41 : anchors.w41 + 15]
    fr3 = seq[anchors.w41 + 15 : anchors.c104 + 1]
    fr4 = seq[anchors.j118 :]

    heavy_score = 0.0
    kappa_score = 0.0
    lambda_score = 0.0

    # J-region (FR4) signals — strongest discriminator
    if fr4.startswith("W"):
        heavy_score += 4.0
    elif fr4.startswith("F"):
        kappa_score += 2.0
        lambda_score += 2.0

    if any(tok in fr4 for tok in ("TVSS", "TVSA", "TLVT", "TTVT", "TPVT")):
        heavy_score += 4.0
    if any(tok in fr4 for tok in ("KVEIK", "KLEIK", "KVEIR", "KLELK", "RLEIK", "KLEVK")):
        kappa_score += 4.5
    if any(tok in fr4 for tok in ("KLTVL", "KVTVL", "QLTVL", "RLTVL", "ELTVL", "TVLG")):
        lambda_score += 4.5

    # FR2 signals
    if _VH_FR2_RE.match(fr2):
        heavy_score += 2.5
    if any(tok in fr2 for tok in ("GLEW", "GLDW", "GLEI")):
        heavy_score += 2.5
    if _VL_FR2_RE.match(fr2):
        kappa_score += 1.5
        lambda_score += 1.5

    # FR3 signals
    if _VH_R75_RE.search(fr3):
        heavy_score += 2.0
    if _VL_FR3_GVP_RE.search(fr3):
        kappa_score += 1.5
        lambda_score += 1.5
    if "GSGSG" in fr3:
        kappa_score += 1.5
    if any(tok in fr3 for tok in ("GSKSG", "GSSSG", "GSNSG", "EDEAD")):
        lambda_score += 2.0

    # N-terminal hints
    if seq.startswith(("EVQL", "QVQL", "QVTL", "QLQL", "DVQL")):
        heavy_score += 1.5
    elif seq.startswith(("DIQM", "EIVL", "DIVM", "EIVM", "DIQL", "DVVMT", "QIVL")):
        kappa_score += 1.5
    elif seq.startswith(("QSVL", "QSAL", "SYVL", "SSEL", "SELT", "QAVL", "ESAL")):
        lambda_score += 1.5

    if heavy_score >= max(kappa_score, lambda_score) and heavy_score >= 4.0:
        return "VH", "HEAVY"
    if kappa_score >= lambda_score and kappa_score >= 3.5:
        return "VK", "LIGHT"
    if lambda_score >= 3.5:
        return "VL", "LIGHT"
    return "UNKNOWN", "UNKNOWN"


def _locate_fr3_start(seq: str, anchors: AnchorPositions, chain_family: str) -> int:
    """Determine 0-based start of IMGT FR3 (IMGT position 66)."""
    cdr2_start = anchors.w41 + 15
    c104 = anchors.c104

    if chain_family == "HEAVY":
        # Strict IMGT VH FR3 is canonically 38 aa (66..104 inclusive -> start = c104 - 37)
        canonical = c104 - 37
        # Refine with conserved R75 (offset +8 into VH FR3) if within ±2 aa
        search_lo = max(cdr2_start + 4, canonical + 4)
        search_hi = min(c104 - 20, canonical + 14)
        if search_lo < search_hi:
            m = _VH_R75_RE.search(seq, search_lo, search_hi)
            if m is not None:
                candidate = m.start() - 8
                if abs(candidate - canonical) <= 2 and cdr2_start + 5 <= candidate <= c104 - 34:
                    return candidate
        return max(cdr2_start + 5, min(canonical, c104 - 34))

    if chain_family == "LIGHT":
        # Strict IMGT VL CDR2 is typically 3 aa (IMGT 56..65), and conserved
        # G[VI]P..RFS begins at IMGT 70 (4 aa after IMGT FR3 start = pos 66).
        search_lo = cdr2_start + 5
        search_hi = min(cdr2_start + 16, c104 - 26)
        if search_lo < search_hi:
            m = _VL_FR3_GVP_RE.search(seq, search_lo, search_hi)
            if m is not None:
                candidate = m.start() - 4
                if cdr2_start + 2 <= candidate <= c104 - 30:
                    return candidate
        # Fallback: canonical 3 aa IMGT CDR-L2
        return min(cdr2_start + 3, c104 - 30)

    # Unknown chain fallback
    return max(cdr2_start + 3, c104 - 36)


def segment_antibody_chain(sequence: str) -> ChainSegmentation:
    """Identify chain type and segment a variable domain using IMGT conserved anchors.

    Returns a ChainSegmentation with ``segmented=False`` (never silently falls
    back to hardcoded residue indices) if canonical V-domain anchors are missing.
    """
    seq = str(sequence or "").strip().upper()
    if not seq or len(seq) < 85 or not set(seq).issubset(VALID_AA):
        return ChainSegmentation(
            sequence=seq,
            chain_type="UNKNOWN",
            chain_family="UNKNOWN",
            segmented=False,
            scheme="imgt_anchor",
            anchors=None,
            regions={},
            residue_regions=("UNSEGMENTED",) * len(seq),
            warnings=("序列过短或含非法氨基酸，无法进行免疫球蛋白可变区锚点切分",),
        )

    c23 = _find_c23(seq)
    j118 = _find_j118(seq)
    w41 = _find_w41(seq, c23) if c23 is not None else None
    c104 = _find_c104(seq, w41, j118) if (w41 is not None and j118 is not None) else None

    if c23 is None or w41 is None or c104 is None or j118 is None:
        missing = [
            name
            for name, val in (("C23", c23), ("W41", w41), ("C104", c104), ("W118/F118", j118))
            if val is None
        ]
        return ChainSegmentation(
            sequence=seq,
            chain_type="UNKNOWN",
            chain_family="UNKNOWN",
            segmented=False,
            scheme="imgt_anchor",
            anchors=None,
            regions={},
            residue_regions=("UNSEGMENTED",) * len(seq),
            warnings=(f"未找到标准 IMGT 保守锚点: {', '.join(missing)}",),
        )

    anchors = AnchorPositions(c23=c23, w41=w41, c104=c104, j118=j118)
    chain_type, chain_family = _classify_chain(seq, anchors)

    cdr1_start = c23 + 4
    fr2_start = w41 - 2
    cdr2_start = w41 + 15
    fr3_start = _locate_fr3_start(seq, anchors, chain_family)
    cdr3_start = c104 + 1
    fr4_start = j118

    boundaries = (
        ("FR1", 0, cdr1_start),
        ("CDR1", cdr1_start, fr2_start),
        ("FR2", fr2_start, cdr2_start),
        ("CDR2", cdr2_start, fr3_start),
        ("FR3", fr3_start, cdr3_start),
        ("CDR3", cdr3_start, fr4_start),
        ("FR4", fr4_start, len(seq)),
    )

    if any(end <= start for _, start, end in boundaries):
        return ChainSegmentation(
            sequence=seq,
            chain_type=chain_type,
            chain_family=chain_family,
            segmented=False,
            scheme="imgt_anchor",
            anchors=anchors,
            regions={},
            residue_regions=("UNSEGMENTED",) * len(seq),
            warnings=("锚点间距异常，区域边界重叠或为空",),
        )

    regions: Dict[str, RegionSpan] = {}
    residue_regions = ["UNSEGMENTED"] * len(seq)
    for name, start, end in boundaries:
        regions[name] = RegionSpan(
            name=name,
            start=start + 1,
            end=end,
            sequence=seq[start:end],
        )
        for i in range(start, end):
            residue_regions[i] = name

    warnings = []
    if chain_type == "UNKNOWN":
        warnings.append("锚点已定位但链型特征不明确（标记为 UNKNOWN）")
    if seq[w41] != "W":
        warnings.append(f"位置 {w41 + 1} 的保守 W41 突变为 {seq[w41]}")

    return ChainSegmentation(
        sequence=seq,
        chain_type=chain_type,
        chain_family=chain_family,
        segmented=True,
        scheme="imgt_anchor",
        anchors=anchors,
        regions=regions,
        residue_regions=tuple(residue_regions),
        warnings=tuple(warnings),
    )
