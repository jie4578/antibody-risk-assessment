"""Antibody bioinformatics v3 package.

Provides zero-C-dependency antibody numbering, biophysics (including MW &
NanoDrop e280), offline Jain 137 clinical reference traffic lights, CDR-H3
clonotyping, 3D PDB/mmCIF rSASA & SAP analysis, zero-shot ESM2 LLR mutation
scoring, and multi-point synthesis order export.

Completely independent from frozen_v1 (core.py / scoring.py) so historical
Phase 4/5/8 validation baselines remain untouched.
"""

from .biophysics import (
    ChainBiophysics,
    PairedFvBiophysics,
    abs_01_percent_280,
    aromatic_fraction,
    compute_chain_biophysics,
    compute_paired_biophysics,
    extinction_coefficient_280,
    gravy,
    isoelectric_point,
    max_window_hydrophobicity,
    max_window_positive_charge,
    molecular_weight,
    net_charge,
)
from .clinical_ref import (
    JAIN137_REFERENCE,
    ClinicalAssessment,
    MetricFlag,
    ReferenceMetricSpec,
    assess_paired_v3,
    evaluate_clinical_flags,
)
from .clonotype import CloneAssignment, cluster_clonotypes
from .combo_mutation import (
    ComboMutationResult,
    evaluate_combo_mutation,
    export_synthesis_fasta,
    export_synthesis_xlsx,
    verify_sequence_diffs,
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
from .structure_3d import (
    Liability3D,
    Residue3D,
    StructureAnalysis3D,
    analyze_antibody_structure,
    load_structure_atoms,
)

__all__ = [
    "AnchorPositions",
    "ChainAnalysisV3",
    "ChainBiophysics",
    "ChainSegmentation",
    "ClinicalAssessment",
    "CloneAssignment",
    "ComboMutationResult",
    "DeRiskingCandidate",
    "ESM2MutationScorer",
    "JAIN137_REFERENCE",
    "Liability3D",
    "LiabilityHit",
    "MetricFlag",
    "MutationScore",
    "PairedAntibodyAnalysisV3",
    "PairedFvBiophysics",
    "ParsedMutation",
    "ReferenceMetricSpec",
    "RegionSpan",
    "Residue3D",
    "SiteProfile",
    "StructureAnalysis3D",
    "abs_01_percent_280",
    "analyze_antibody_structure",
    "analyze_antibody_v3",
    "analyze_chain_v3",
    "apply_mutations",
    "aromatic_fraction",
    "assess_paired_v3",
    "classify_llr",
    "cluster_clonotypes",
    "compute_chain_biophysics",
    "compute_paired_biophysics",
    "evaluate_clinical_flags",
    "evaluate_combo_mutation",
    "export_synthesis_fasta",
    "export_synthesis_xlsx",
    "extinction_coefficient_280",
    "gravy",
    "isoelectric_point",
    "load_structure_atoms",
    "max_window_hydrophobicity",
    "max_window_positive_charge",
    "molecular_weight",
    "net_charge",
    "parse_mutations",
    "scan_chain_liabilities",
    "segment_antibody_chain",
    "verify_sequence_diffs",
]
