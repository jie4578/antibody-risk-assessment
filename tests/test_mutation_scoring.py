"""Fast offline unit tests for ESM2 zero-shot mutation scoring & de-risking."""

from __future__ import annotations

import pytest

from antibody_bio import (
    ESM2MutationScorer,
    analyze_chain_v3,
    classify_llr,
    parse_mutations,
)
from antibody_bio.mutation_scoring import CANONICAL_AAS

TRASTUZUMAB_VH = (
    "EVQLVESGGGLVQPGGSLRLSCAASGFNIKDTYIHWVRQAPGKGLEWVARIYPTNGYTRYADSVKGRFTISADTSKNTAYLQMNSLRAEDTAVYYCSRWGGDGFYAMDYWGQGTLVTVSS"
)


def _fake_provider(sequence, positions):
    """Deterministic mock log-prob provider for instant offline tests."""
    out = {}
    for pos in positions:
        wt = sequence[pos - 1]
        # Give S and D high probability at pos 55, Q neutral, W strongly disfavored
        lps = {aa: -4.0 for aa in CANONICAL_AAS}
        lps[wt] = -2.0
        if pos == 55:
            lps["S"] = -0.5  # LLR = +1.5 (clean de-risk)
            lps["D"] = -0.3  # LLR = +1.7 (TRAP: turns NG into DG isomerization!)
            lps["Q"] = -2.2  # LLR = -0.2 (clean de-risk)
            lps["W"] = -8.0  # LLR = -6.0 (deleterious + new trp_oxidation!)
        elif pos == 56:
            lps["A"] = -1.2  # LLR = +0.8 (clean de-risk)
            lps["S"] = -0.8  # LLR = +1.2 (TRAP: turns NG into NS medium deamidation!)
        out[pos] = lps
    return out


def test_parse_single_and_multi_mutations_and_validation():
    m1 = parse_mutations("N55Q", TRASTUZUMAB_VH)
    assert len(m1) == 1 and m1[0].label == "N55Q"

    m2 = parse_mutations("N55Q, G56A", TRASTUZUMAB_VH)
    assert [m.label for m in m2] == ["N55Q", "G56A"]

    with pytest.raises(ValueError, match="实际残基"):
        parse_mutations("A55Q", TRASTUZUMAB_VH)

    with pytest.raises(ValueError, match="重复突变"):
        parse_mutations("N55Q,N55S", TRASTUZUMAB_VH)


def test_score_mutation_computes_llr_and_biophysical_deltas():
    scorer = ESM2MutationScorer(log_prob_provider=_fake_provider)
    res = scorer.score_mutation(TRASTUZUMAB_VH, "N55Q")
    assert res.mutations == ("N55Q",)
    assert res.total_llr == pytest.approx(-0.2)
    assert res.tolerance_tier == "neutral"
    assert res.mutant_sequence[54] == "Q"
    assert abs(res.delta_net_charge_ph74) < 0.05  # N -> Q is charge-neutral

    res_acid = scorer.score_mutation(TRASTUZUMAB_VH, "N55D")
    assert res_acid.delta_net_charge_ph74 == pytest.approx(-1.0, abs=0.05)  # N -> D adds -1 charge

    res_multi = scorer.score_mutation(TRASTUZUMAB_VH, "N55S,G56A")
    assert res_multi.total_llr == pytest.approx(1.5 + 0.8)
    assert res_multi.tolerance_tier == "favorable"


def test_derisking_scanner_catches_new_liability_traps():
    scorer = ESM2MutationScorer(log_prob_provider=_fake_provider)
    an = analyze_chain_v3(TRASTUZUMAB_VH, chain_label="VH")
    ng_hit = next(h for h in an.liabilities if h.category == "deamidation" and h.motif == "NG")

    cands = scorer.scan_liability_derisking(TRASTUZUMAB_VH, ng_hit, top_k=0)
    by_mut = {c.mutation: c for c in cands}

    # N55D has higher LLR (+1.7) than N55S (+1.5), BUT creates DG isomerization trap!
    assert by_mut["N55D"].target_resolved is True
    assert by_mut["N55D"].clean_derisk is False
    assert any("isomerization:DG" in s for s in by_mut["N55D"].new_liabilities)

    # G56S removes NG, BUT creates NS medium deamidation trap!
    assert by_mut["G56S"].target_resolved is True
    assert by_mut["G56S"].clean_derisk is False
    assert any("deamidation:NS" in s for s in by_mut["G56S"].new_liabilities)

    # N55S and G56A are clean de-risks and must rank ABOVE N55D
    assert by_mut["N55S"].clean_derisk is True
    assert by_mut["G56A"].clean_derisk is True
    assert cands[0].mutation == "N55S"
    assert cands[1].mutation == "G56A"


def test_classify_llr_tiers():
    assert classify_llr(0.5) == "favorable"
    assert classify_llr(-1.0) == "neutral"
    assert classify_llr(-3.0) == "caution"
    assert classify_llr(-6.0) == "deleterious"
