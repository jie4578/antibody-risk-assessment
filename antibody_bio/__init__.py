"""Antibody bioinformatics v3 package (IMGT-anchor numbering, biophysics, wet-lab liabilities).

Independent from frozen_v1 (core.py / scoring.py) so historical Phase 4/5/8
validation baselines remain untouched.
"""

from .biophysics import (
    ChainBiophysics,
    PairedFvBiophysics,
    aromatic_fraction,
    compute_chain_biophysics,
    compute_paired_biophysics,
    gravy,
    isoelectric_point,
    max_window_hydrophobicity,
    max_window_positive_charge,
    net_charge,
)
from .liabilities import (
    ChainAnalysisV3,
    LiabilityHit,
    PairedAntibodyAnalysisV3,
    analyze_antibody_v3,
    analyze_chain_v3,
    scan_chain_liabilities,
)
from .mutation_scoring import (
    DeRiskingCandidate,
    ESM2MutationScorer,
    MutationScore,
    ParsedMutation,
    SiteProfile,
    apply_mutations,
    classify_llr,
    parse_mutations,
)
from .numbering import (
    AnchorPositions,
    ChainSegmentation,
    RegionSpan,
    segment_antibody_chain,
)

__all__ = [
    "AnchorPositions",
    "ChainAnalysisV3",
    "ChainBiophysics",
    "ChainSegmentation",
    "DeRiskingCandidate",
    "ESM2MutationScorer",
    "LiabilityHit",
    "MutationScore",
    "PairedAntibodyAnalysisV3",
    "PairedFvBiophysics",
    "ParsedMutation",
    "RegionSpan",
    "SiteProfile",
    "analyze_antibody_v3",
    "analyze_chain_v3",
    "apply_mutations",
    "aromatic_fraction",
    "classify_llr",
    "compute_chain_biophysics",
    "compute_paired_biophysics",
    "gravy",
    "isoelectric_point",
    "max_window_hydrophobicity",
    "max_window_positive_charge",
    "net_charge",
    "parse_mutations",
    "scan_chain_liabilities",
    "segment_antibody_chain",
]
