"""CDR-H3 clonotyping (antibody clone family clustering) for batch screening.

Prevents the classic wet-lab mistake of spending weeks expressing and purifying
10+ clones that actually belong to the same B-cell clonal lineage (identical
CDR-H3 length & >= 80% amino acid identity).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class CloneAssignment:
    antibody_id: str
    clonotype_id: str       # e.g. "CLN-001" or "UNCLUSTERED"
    family_size: int
    is_representative: bool
    cdr_h3: str
    identity_to_rep: float  # 0.0..1.0
    exact_duplicate_of: str = ""


def _cdr_h3_identity(a: str, b: str) -> float:
    if not a or len(a) != len(b):
        return 0.0
    matches = sum(1 for x, y in zip(a, b) if x == y)
    return matches / len(a)


def cluster_clonotypes(
    records: Sequence[Tuple[str, str, str, str]],
    *,
    identity_threshold: float = 0.80,
) -> Dict[str, CloneAssignment]:
    """Cluster antibodies into clonotypes by identical CDR-H3 length + sequence identity.

    Args:
        records: Sequence of (record_key, antibody_id, cdr_h3, full_pair_key) where
            ``record_key`` uniquely identifies each row (handling duplicate IDs cleanly).
        identity_threshold: Minimum amino-acid identity across CDR-H3 to join an
            existing clonotype (default 0.80, standard Ig repertoire convention).

    Returns:
        Mapping ``record_key -> CloneAssignment``.
    """
    # Greedy centroid clustering ordered by input order (deterministic, fast O(N*K))
    clusters: List[Dict[str, object]] = []
    seen_exact: Dict[str, str] = {}
    raw_members: List[Tuple[str, str, str, Optional[int], float, str]] = []

    for rec_key, ab_id, cdr_h3, pair_key in records:
        h3 = str(cdr_h3 or "").strip().upper()
        dup_of = ""
        if pair_key:
            if pair_key in seen_exact:
                dup_of = seen_exact[pair_key]
            else:
                seen_exact[pair_key] = ab_id

        if not h3:
            raw_members.append((rec_key, ab_id, "", None, 0.0, dup_of))
            continue

        best_idx: Optional[int] = None
        best_id = -1.0
        for idx, cl in enumerate(clusters):
            rep_h3 = str(cl["rep_h3"])
            if len(rep_h3) != len(h3):
                continue
            ident = _cdr_h3_identity(h3, rep_h3)
            if ident >= identity_threshold and ident > best_id:
                best_id = ident
                best_idx = idx

        if best_idx is None:
            best_idx = len(clusters)
            clusters.append({"rep_key": rec_key, "rep_h3": h3, "count": 0})
            best_id = 1.0

        clusters[best_idx]["count"] = int(clusters[best_idx]["count"]) + 1
        raw_members.append((rec_key, ab_id, h3, best_idx, best_id, dup_of))

    # Number families from largest to smallest (CLN-001 = biggest clone family)
    order = sorted(range(len(clusters)), key=lambda i: (-int(clusters[i]["count"]), i))
    label_map = {old_idx: f"CLN-{rank:03d}" for rank, old_idx in enumerate(order, 1)}

    out: Dict[str, CloneAssignment] = {}
    for rec_key, ab_id, h3, cl_idx, ident, dup_of in raw_members:
        if cl_idx is None:
            out[rec_key] = CloneAssignment(
                antibody_id=ab_id,
                clonotype_id="未聚类",
                family_size=0,
                is_representative=False,
                cdr_h3="",
                identity_to_rep=0.0,
                exact_duplicate_of=dup_of,
            )
            continue
        cl = clusters[cl_idx]
        out[rec_key] = CloneAssignment(
            antibody_id=ab_id,
            clonotype_id=label_map[cl_idx],
            family_size=int(cl["count"]),
            is_representative=(cl["rep_key"] == rec_key),
            cdr_h3=h3,
            identity_to_rep=round(ident, 3),
            exact_duplicate_of=dup_of,
        )
    return out
