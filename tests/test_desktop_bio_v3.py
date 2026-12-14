"""Desktop UI tests for antibody_bio v3 and ESM2 LLR / de-risking integration."""

from __future__ import annotations

import os
import pytest

from antibody_bio import ESM2MutationScorer
from antibody_bio.mutation_scoring import CANONICAL_AAS

TRASTUZUMAB_VH = (
    "EVQLVESGGGLVQPGGSLRLSCAASGFNIKDTYIHWVRQAPGKGLEWVARIYPTNGYTRYADSVKGRFTISADTSKNTAYLQMNSLRAEDTAVYYCSRWGGDGFYAMDYWGQGTLVTVSS"
)
TRASTUZUMAB_VL = (
    "DIQMTQSPSSLSASVGDRVTITCRASQDVNTAVAWYQQKPGKAPKLLIYSASFLYSGVPSRFSGSRSGTDFTLTISSLQPEDFATYYCQQHYTTPPTFGQGTKVEIK"
)
SECUKINUMAB_VL = (
    "EIVLTQSPGTLSLSPGERATLSCRASQSVSSSYLAWYQQKPGQAPRLLIYGASSRATGIPDRFSGSGSGTDFTLTISRLEPEDFAVYYCQQYGSSPCTFGQGTRLEIK"
)


def _mock_provider(sequence, positions):
    out = {}
    for pos in positions:
        wt = sequence[pos - 1]
        lps = {aa: -4.0 for aa in CANONICAL_AAS}
        lps[wt] = -2.0
        if pos == 55:
            lps["S"] = -0.3  # LLR = +1.7 (clean)
            lps["D"] = -0.1  # LLR = +1.9 (TRAP: creates DG)
            lps["Q"] = -2.3  # LLR = -0.3 (neutral)
        out[pos] = lps
    return out


def test_single_analysis_displays_v3_imgt_segmentation_biophysics_and_dual_chain_liabilities():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from desktop.widgets.single_analysis import SingleAnalysisPage

    app = QApplication.instance() or QApplication([])
    page = SingleAnalysisPage()
    page.set_input("Trastuzumab", TRASTUZUMAB_VH, analyze=True, vl_sequence=TRASTUZUMAB_VL)

    seg_text = page.v3_segmentation.text()
    assert "CDR1=GFNIKDTY(8)" in seg_text
    assert "CDR2=IYPTNGYT(8)" in seg_text
    assert "CDR3=SRWGGDGFYAMDY(13)" in seg_text
    assert "κ 轻链 (Vκ)" in seg_text
    assert "CDR3=QQHYTTPPT(9)" in seg_text

    bp_text = page.v3_biophysics.text()
    assert "配对 Fv" in bp_text
    assert "理论 pI =" in bp_text
    assert "FvCSP(pH 7.4)" in bp_text

    # v3 table covers both VH and VL, including W oxidation in CDR3 without flagging W41/W118
    chains_in_table = {page.v3_table.item(r, 0).text() for r in range(page.v3_table.rowCount())}
    cats_in_table = {page.v3_table.item(r, 3).text() for r in range(page.v3_table.rowCount())}
    assert {"VH", "VL"}.issubset(chains_in_table)
    assert "色氨酸氧化" in cats_in_table
    assert "脱酰胺" in cats_in_table

    page.clear()
    assert page.v3_table.rowCount() == 0
    page.deleteLater()
    app.processEvents()


def test_mutation_page_esm2_llr_and_derisking_workflow(monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from desktop.widgets.mutation import MutationPage

    app = QApplication.instance() or QApplication([])
    scorer = ESM2MutationScorer(log_prob_provider=_mock_provider)
    page = MutationPage(esm_scorer=scorer)

    # Run Worker tasks synchronously in-thread during this deterministic test
    monkeypatch.setattr(page.pool, "start", lambda worker: worker.run())

    page.load_sequence("Trastuzumab", TRASTUZUMAB_VH, "VH", vh_sequence=TRASTUZUMAB_VH, vl_sequence=TRASTUZUMAB_VL)
    assert page.derisk_target_combo.count() > 0
    assert page.derisk_scan_button.isEnabled()

    # 1. Score single mutation N55Q
    page.mutation.setText("N55Q")
    page.score_current_mutation_llr()
    assert "N55Q" in page.esm_llr_result.text()
    assert "-0.300" in page.esm_llr_result.text()
    assert "中性可耐受" in page.esm_llr_result.text()

    # 2. Select NG@55-56 and run de-risking saturation scan
    ng_idx = next(
        i for i in range(page.derisk_target_combo.count())
        if "NG@55-56" in page.derisk_target_combo.itemText(i)
    )
    page.derisk_target_combo.setCurrentIndex(ng_idx)
    page.run_derisking_scan()
    assert page.derisk_table.rowCount() == 38
    # N55S (clean de-risk) must rank #1 ahead of N55D (DG trap)
    assert page.derisk_table.item(0, 0).text() == "N55S"
    assert "干净去风险" in page.derisk_table.item(0, 5).text()
    assert "拦截到新增风险陷阱" in page.derisk_status.text()

    # 3. Selecting row 0 and applying fills self.mutation
    page.derisk_table.selectRow(0)
    page._apply_selected_derisk()
    assert page.mutation.text() == "N55S"

    # 4. Secukinumab VL automatically surfaces unpaired_cys in dropdown
    page.load_sequence("Secukinumab", SECUKINUMAB_VL, "VL")
    combo_items = [page.derisk_target_combo.itemText(i) for i in range(page.derisk_target_combo.count())]
    assert any("未配对半胱氨酸" in txt for txt in combo_items)

    page.deleteLater()
    app.processEvents()
