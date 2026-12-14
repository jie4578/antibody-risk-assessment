"""Wet-lab antibody chemical & PTM liability scanner (v3, IMGT-anchor aware).

Key biological upgrades over frozen_v1:
  - Uses true IMGT-anchor VH/VL segmentation rather than fixed indices.
  - Adds Tryptophan (W) oxidation while EXCLUDING conserved structural W41/W118.
  - Adds Unpaired Cysteine detection while EXCLUDING canonical disulfide C23/C104
    (and distinguishing odd free Cys vs even intra-CDR3 Cys pairs).
  - Adds Acid Hydrolysis (DP), N-terminal Pyroglutamate (Q/E at pos 1),
    and Integrin/Polyreactivity motifs (RGD, KGD, NGR).
  - Keeps overlapping N-glycosylation (N[^P][ST]) enumeration.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Dict, List, Optional, Tuple

from .biophysics import (
    ChainBiophysics,
    PairedFvBiophysics,
    compute_chain_biophysics,
    compute_paired_biophysics,
)
from .numbering import ChainSegmentation, segment_antibody_chain

CDR_NAMES = frozenset({"CDR1", "CDR2", "CDR3"})

# (category, motif, severity, description)
_SEQ_MOTIFS: Tuple[Tuple[str, str, str, str], ...] = (
    # Deamidation
    ("deamidation", "NG", "high", "Asn-Gly 脱酰胺高风险位点（CDR 区易影响亲和力与电荷异质性）"),
    ("deamidation", "NS", "medium", "Asn-Ser 脱酰胺中风险位点"),
    ("deamidation", "NN", "medium", "Asn-Asn 脱酰胺中风险位点"),
    ("deamidation", "NT", "low", "Asn-Thr 脱酰胺低风险观察位点"),
    ("deamidation", "NH", "low", "Asn-His 脱酰胺低风险观察位点"),
    # Isomerization
    ("isomerization", "DG", "high", "Asp-Gly 异构化高风险位点"),
    ("isomerization", "DS", "medium", "Asp-Ser 异构化中风险位点"),
    ("isomerization", "DA", "low", "Asp-Ala 异构化低风险位点"),
    ("isomerization", "DT", "low", "Asp-Thr 异构化低风险位点"),
    # Acid hydrolysis / fragmentation
    ("acid_cleavage", "DP", "medium", "Asp-Pro 酸性水解/断链风险位点（低 pH 病毒灭活/纯化阶段敏感）"),
    # Methionine oxidation
    ("met_oxidation", "M", "medium", "甲硫氨酸（M）侧链硫醚易氧化，影响稳定性与结合活性"),
    # Integrin-binding / polyreactivity motifs
    ("integrin_motif", "RGD", "medium", "RGD 整合素结合基序，可能引起脱靶黏附或非特异性结合"),
    ("integrin_motif", "KGD", "low", "KGD 整合素样基序"),
    ("integrin_motif", "NGR", "low", "NGR 整合素样基序（脱酰胺后可转为 isoDGR）"),
)

_NGLYCO_RE = re.compile(r"N[^P][ST]")


@dataclass(frozen=True)
class LiabilityHit:
    chain: str            # "VH", "VK", "VL", etc.
    category: str
    motif: str
    start: int            # 1-based inclusive
    end: int              # 1-based inclusive
    region: str           # FR1 / CDR1 / ... / UNSEGMENTED
    in_cdr: bool
    severity: str         # "high" | "medium" | "low" | "info"
    context: str
    description: str

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ChainAnalysisV3:
    segmentation: ChainSegmentation
    biophysics: ChainBiophysics
    liabilities: Tuple[LiabilityHit, ...]

    @property
    def cdr_liabilities(self) -> Tuple[LiabilityHit, ...]:
        return tuple(h for h in self.liabilities if h.in_cdr)

    def count_by_category(self, *, cdr_only: bool = False) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for h in self.liabilities:
            if cdr_only and not h.in_cdr:
                continue
            counts[h.category] = counts.get(h.category, 0) + 1
        return counts


@dataclass(frozen=True)
class PairedAntibodyAnalysisV3:
    vh: ChainAnalysisV3
    vl: ChainAnalysisV3
    biophysics: PairedFvBiophysics

    @property
    def all_liabilities(self) -> Tuple[LiabilityHit, ...]:
        return self.vh.liabilities + self.vl.liabilities


def _context(seq: str, start0: int, end0: int, flank: int = 3) -> str:
    return seq[max(0, start0 - flank) : min(len(seq), end0 + flank)]


def scan_chain_liabilities(seg: ChainSegmentation, *, chain_label: Optional[str] = None) -> Tuple[LiabilityHit, ...]:
    """Scan a segmented antibody V-domain for wet-lab chemical/PTM liabilities."""
    seq = seg.sequence
    if not seq:
        return ()

    label = chain_label or seg.chain_type
    hits: List[LiabilityHit] = []

    # Structural anchor indices (0-based) to exclude from false-positive W/C flags
    canonical_cys = {seg.anchors.c23, seg.anchors.c104} if seg.anchors else set()
    canonical_trp = set()
    if seg.anchors:
        if seq[seg.anchors.w41] == "W":
            canonical_trp.add(seg.anchors.w41)
        if seq[seg.anchors.j118] == "W":
            canonical_trp.add(seg.anchors.j118)

    # 1. Fixed linear motifs (deamidation, isomerization, DP cleavage, M oxidation, integrin)
    for category, motif, severity, desc in _SEQ_MOTIFS:
        w = len(motif)
        pos = seq.find(motif, 0)
        while pos != -1:
            region = seg.region_at(pos + 1)
            hits.append(
                LiabilityHit(
                    chain=label,
                    category=category,
                    motif=motif,
                    start=pos + 1,
                    end=pos + w,
                    region=region,
                    in_cdr=region in CDR_NAMES,
                    severity=severity,
                    context=_context(seq, pos, pos + w),
                    description=desc,
                )
            )
            pos = seq.find(motif, pos + 1)

    # 2. Tryptophan (W) oxidation — excluding conserved buried W41 and W118
    for pos, aa in enumerate(seq):
        if aa != "W" or pos in canonical_trp:
            continue
        region = seg.region_at(pos + 1)
        in_cdr = region in CDR_NAMES
        hits.append(
            LiabilityHit(
                chain=label,
                category="trp_oxidation",
                motif="W",
                start=pos + 1,
                end=pos + 1,
                region=region,
                in_cdr=in_cdr,
                severity="high" if in_cdr else "low",
                context=_context(seq, pos, pos + 1),
                description="非保守色氨酸（W）易光氧化/自由基氧化（已排除保守框架 W41/W118）",
            )
        )

    # 3. Overlapping N-glycosylation sequons (N-X-S/T, X != P)
    for pos in range(len(seq) - 2):
        m = _NGLYCO_RE.match(seq, pos)
        if m is None:
            continue
        region = seg.region_at(pos + 1)
        hits.append(
            LiabilityHit(
                chain=label,
                category="n_glycosylation",
                motif=m.group(),
                start=pos + 1,
                end=pos + 3,
                region=region,
                in_cdr=region in CDR_NAMES,
                severity="high",
                context=_context(seq, pos, pos + 3),
                description="潜在 Fab 区 N-连接糖基化位点（可能导致糖型异质性或遮挡结合面）",
            )
        )

    # 4. Non-canonical / unpaired Cysteine (excluding conserved C23 & C104)
    extra_cys = [pos for pos, aa in enumerate(seq) if aa == "C" and pos not in canonical_cys]
    if extra_cys:
        all_in_cdr3_pair = (
            len(extra_cys) % 2 == 0
            and all(seg.region_at(p + 1) == "CDR3" for p in extra_cys)
        )
        for pos in extra_cys:
            region = seg.region_at(pos + 1)
            hits.append(
                LiabilityHit(
                    chain=label,
                    category="extra_cys_pair" if all_in_cdr3_pair else "unpaired_cys",
                    motif="C",
                    start=pos + 1,
                    end=pos + 1,
                    region=region,
                    in_cdr=region in CDR_NAMES,
                    severity="medium" if all_in_cdr3_pair else "high",
                    context=_context(seq, pos, pos + 1),
                    description=(
                        "CDR3 内成对额外半胱氨酸（可能形成非经典链内二硫键，仍需确认错配风险）"
                        if all_in_cdr3_pair
                        else "未配对自由半胱氨酸（极易发生二聚体聚集、半胱氨酸化或二硫键错配）"
                    ),
                )
            )

    # 5. N-terminal pyroglutamate cyclization (Q or E at position 1)
    if seq[0] in ("Q", "E"):
        hits.append(
            LiabilityHit(
                chain=label,
                category="nterm_pyroglu",
                motif=seq[0],
                start=1,
                end=1,
                region=seg.region_at(1),
                in_cdr=False,
                severity="info",
                context=_context(seq, 0, 1),
                description=(
                    "N 端谷氨酰胺（Q）易自发环化形成焦谷氨酸（pGlu），属常见电荷异质性修饰"
                    if seq[0] == "Q"
                    else "N 端谷氨酸（E）可缓慢环化形成焦谷氨酸（pGlu），常见于长期储存"
                ),
            )
        )

    hits.sort(key=lambda h: (h.start, h.category, h.motif))
    return tuple(hits)


def analyze_chain_v3(sequence: str, *, chain_label: Optional[str] = None) -> ChainAnalysisV3:
    """Run full v3 segmentation, biophysics, and liability analysis on one chain."""
    seg = segment_antibody_chain(sequence)
    bp = compute_chain_biophysics(seg)
    liab = scan_chain_liabilities(seg, chain_label=chain_label)
    return ChainAnalysisV3(segmentation=seg, biophysics=bp, liabilities=liab)


def analyze_antibody_v3(vh_sequence: str, vl_sequence: str) -> PairedAntibodyAnalysisV3:
    """Run full v3 paired VH + VL antibody bioinformatics analysis."""
    vh = analyze_chain_v3(vh_sequence, chain_label="VH")
    vl = analyze_chain_v3(vl_sequence, chain_label="VL")
    fv_bp = compute_paired_biophysics(vh.segmentation, vl.segmentation)
    return PairedAntibodyAnalysisV3(vh=vh, vl=vl, biophysics=fv_bp)
