"""Unit tests for antibody_bio v3 (IMGT-anchor numbering, biophysics, liabilities)."""

from __future__ import annotations

import math

import pytest

from antibody_bio import (
    analyze_antibody_v3,
    analyze_chain_v3,
    gravy,
    isoelectric_point,
    net_charge,
    segment_antibody_chain,
)

# Public reference clinical antibody variable domains (IMGT / INN sequences)
TRASTUZUMAB_VH = (
    "EVQLVESGGGLVQPGGSLRLSCAASGFNIKDTYIHWVRQAPGKGLEWVARIYPTNGYTRYADSVKGRFTISADTSKNTAYLQMNSLRAEDTAVYYCSRWGGDGFYAMDYWGQGTLVTVSS"
)
TRASTUZUMAB_VL = (
    "DIQMTQSPSSLSASVGDRVTITCRASQDVNTAVAWYQQKPGKAPKLLIYSASFLYSGVPSRFSGSRSGTDFTLTISSLQPEDFATYYCQQHYTTPPTFGQGTKVEIK"
)
# Olaratumab VH: somatic hypermutation in FR4 J-motif (WDQGTLVTVSS instead of WGQGT)
OLARATUMAB_VH = (
    "QLQLQESGPGLVKPSETLSLTCTVSGGSINSSSYYWGWIRQPPGKGLEWIGSFFYTGSTYYNPSLRSRLTISVDTSKNQFSLMLSSVTAADTAVYYCARQSTYYYGSGNYYGWFDRWDQGTLVTVSS"
)
# Secukinumab VL: famous unpaired free Cys in CDR-L3
SECUKINUMAB_VL = (
    "EIVLTQSPGTLSLSPGERATLSCRASQSVSSSYLAWYQQKPGQAPRLLIYGASSRATGIPDRFSGSGSGTDFTLTISRLEPEDFAVYYCQQYGSSPCTFGQGTRLEIK"
)
# Seribantumab VL (lambda): unpaired Cys immediately after C104 (YYCC)
SERIBANTUMAB_VL = (
    "QSALTQPASVSGSPGQSITISCTGTSSDVGSYNVVSWYQQHPGKAPKLIIYEVSQRPSGVSNRFSGSKSGNTASLTISGLQTEDEADYYCCSYAGSSIFVIFGGGTKVTVL"
)
# Otelixizumab VL (murine/chimeric lambda): FR3 insertion + non-canonical WYQLY FR2
OTELIXIZUMAB_VL = (
    "DIQLTQPNSVSTSLGSTVKLSCTLSSGNIENNYVHWYQLYEGRSPTTMIYDDDKRPDGVPDRFSGSIDRSSNSAFLTIHNVAIEDEAIYFCHSYVSSFNVFGGGTKLTVL"
)


def test_trastuzumab_imgt_segmentation_exact():
    vh = segment_antibody_chain(TRASTUZUMAB_VH)
    vl = segment_antibody_chain(TRASTUZUMAB_VL)

    assert vh.segmented and vh.chain_type == "VH" and vh.chain_family == "HEAVY"
    assert vh.region_seq("CDR1") == "GFNIKDTY"
    assert vh.region_seq("CDR2") == "IYPTNGYT"
    assert vh.region_seq("CDR3") == "SRWGGDGFYAMDY"
    assert vh.region_seq("FR4") == "WGQGTLVTVSS"
    assert "".join(vh.region_seq(r) for r in ("FR1", "CDR1", "FR2", "CDR2", "FR3", "CDR3", "FR4")) == TRASTUZUMAB_VH

    assert vl.segmented and vl.chain_type == "VK" and vl.chain_family == "LIGHT"
    assert vl.region_seq("CDR1") == "QDVNTA"
    assert vl.region_seq("CDR2") == "SAS"
    assert vl.region_seq("CDR3") == "QQHYTTPPT"
    assert vl.region_seq("FR4") == "FGQGTKVEIK"
    assert "".join(vl.region_seq(r) for r in ("FR1", "CDR1", "FR2", "CDR2", "FR3", "CDR3", "FR4")) == TRASTUZUMAB_VL


def test_challenging_clinical_chains_segment_accurately():
    ola = segment_antibody_chain(OLARATUMAB_VH)
    assert ola.segmented and ola.chain_type == "VH"
    assert ola.region_seq("CDR3") == "ARQSTYYYGSGNYYGWFDR"
    assert ola.region_seq("FR4") == "WDQGTLVTVSS"

    seri = segment_antibody_chain(SERIBANTUMAB_VL)
    assert seri.segmented and seri.chain_type == "VL" and seri.chain_family == "LIGHT"
    assert seri.region_seq("CDR3") == "CSYAGSSIFVI"

    otel = segment_antibody_chain(OTELIXIZUMAB_VL)
    assert otel.segmented and otel.chain_type == "VL"
    assert otel.region_seq("CDR2") == "DDD"
    assert otel.region_seq("CDR3") == "HSYVSSFNV"


def test_invalid_or_non_antibody_sequence_fails_honestly():
    bad = segment_antibody_chain("ACDEFGHIKLMNPQRSTVWY")
    assert not bad.segmented
    assert bad.chain_type == "UNKNOWN"
    assert bad.region_at(1) == "UNSEGMENTED"
    assert bad.warnings


def test_canonical_trp_and_cys_are_excluded_while_real_liabilities_are_flagged():
    res_vh = analyze_chain_v3(TRASTUZUMAB_VH, chain_label="VH")
    cats = {h.category for h in res_vh.liabilities}
    # Canonical C23/C104 must NOT be flagged as unpaired_cys
    assert "unpaired_cys" not in cats
    # Canonical W41 (pos 36) and W118 (pos 110) must NOT be flagged as trp_oxidation
    trp_positions = {h.start for h in res_vh.liabilities if h.category == "trp_oxidation"}
    assert (res_vh.segmentation.anchors.w41 + 1) not in trp_positions
    assert (res_vh.segmentation.anchors.j118 + 1) not in trp_positions
    # Trastuzumab CDR-H3 W99 IS a real non-canonical CDR Trp oxidation site
    assert any(h.category == "trp_oxidation" and h.region == "CDR3" for h in res_vh.liabilities)
    # Trastuzumab CDR-H2 NG (pos 55-56) is flagged in CDR2
    assert any(h.category == "deamidation" and h.motif == "NG" and h.region == "CDR2" for h in res_vh.liabilities)

    # Secukinumab & Seribantumab unpaired free Cys MUST be detected in CDR3
    sec = analyze_chain_v3(SECUKINUMAB_VL, chain_label="VL")
    assert any(h.category == "unpaired_cys" and h.region == "CDR3" for h in sec.liabilities)

    seri = analyze_chain_v3(SERIBANTUMAB_VL, chain_label="VL")
    assert any(h.category == "unpaired_cys" and h.region == "CDR3" and h.start == 91 for h in seri.liabilities)


def test_biophysics_textbook_properties():
    # Basic charge physics: poly-K is positive at pH 7.4, poly-D is negative
    assert net_charge("KKKKKK", ph=7.4) > 5.0
    assert net_charge("DDDDDD", ph=7.4) < -5.0
    # Charge at 3-decimal rounded theoretical pI is ~0
    pi_val = isoelectric_point(TRASTUZUMAB_VH, disulfide_cys=2)
    assert 6.0 < pi_val < 10.5
    assert abs(net_charge(TRASTUZUMAB_VH, ph=pi_val, disulfide_cys=2)) < 5e-3
    # Hydrophobic isoleucine vs charged arginine GRAVY
    assert gravy("IIIII") == pytest.approx(4.5)
    assert gravy("RRRRR") == pytest.approx(-4.5)

    paired = analyze_antibody_v3(TRASTUZUMAB_VH, TRASTUZUMAB_VL)
    bp = paired.biophysics
    assert bp.fv_length == len(TRASTUZUMAB_VH) + len(TRASTUZUMAB_VL)
    assert bp.cdr_h3_length == len("SRWGGDGFYAMDY")
    assert bp.cdr_l3_length == len("QQHYTTPPT")
    assert math.isclose(bp.fv_csp_ph74, bp.vh.net_charge_ph74 * bp.vl.net_charge_ph74, abs_tol=1e-2)
