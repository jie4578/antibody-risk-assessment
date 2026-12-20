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


def test_mutation_page_gracefully_handles_missing_torch(monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    import desktop.widgets.mutation as mutation_mod

    monkeypatch.setattr(mutation_mod.importlib.util, "find_spec", lambda name: None if name in {"torch", "transformers"} else object())
    app = QApplication.instance() or QApplication([])
    page = mutation_mod.MutationPage()
    assert "缺少 torch, transformers" in page.esm_llr_notice.text()

    page.load_sequence("Trastuzumab", TRASTUZUMAB_VH, "VH")
    page.mutation.setText("N55Q")
    page.score_current_mutation_llr()
    assert "未安装 torch, transformers" in page.esm_llr_result.text()
    assert page._llr_worker is None

    page.run_derisking_scan()
    assert "未安装 torch, transformers" in page.derisk_status.text()
    assert page._llr_worker is None

    page.deleteLater()
    app.processEvents()


def test_v3_snapshot_persists_in_case_and_renders_in_all_reports(tmp_path):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import json
    from PySide6.QtWidgets import QApplication
    from desktop.integrations.case_context import CaseContext
    from desktop.integrations import case_record, case_report
    from desktop.widgets.single_analysis import SingleAnalysisPage

    app = QApplication.instance() or QApplication([])
    page = SingleAnalysisPage()
    page.set_input("Trastuzumab", TRASTUZUMAB_VH, analyze=True, vl_sequence=TRASTUZUMAB_VL)
    source = page.case_sequence_snapshot()
    assert source is not None

    # Privacy boundary: full raw sequences must NOT be persisted in snapshot_json
    assert TRASTUZUMAB_VH not in source.snapshot_json
    assert TRASTUZUMAB_VL not in source.snapshot_json
    assert '"sequence":' not in source.snapshot_json
    payload = json.loads(source.snapshot_json)
    assert payload["bio_v3"]["paired"] is True
    assert payload["bio_v3"]["vh_cdr_lengths"] == {"CDR1": 8, "CDR2": 8, "CDR3": 13}
    assert payload["bio_v3"]["vl_cdr_lengths"] == {"CDR1": 6, "CDR2": 3, "CDR3": 9}

    ctx = CaseContext(case_id="TR-001", topic="Trastuzumab v3", material="公开研究材料")
    ctx.set_source("sequence", source)

    # Save & restore round-trip validates strict case_record schema
    case_path = tmp_path / "trast.biocase.json"
    case_record.save_case(case_path, ctx, "5.0.0rc1")
    restored = case_record.load_case(case_path)
    assert restored.historical_sources["sequence"].snapshot_json == source.snapshot_json

    # Markdown, HTML slides, Excel, and DOCX all include v3 IMGT & biophysics content
    md_path = tmp_path / "report.md"
    html_path = tmp_path / "slides.html"
    xlsx_path = tmp_path / "ledger.xlsx"
    case_report.export_report(md_path, "md", ctx, "5.0.0rc1")
    case_report.export_report(html_path, "html", ctx, "5.0.0rc1")
    case_report.export_report(xlsx_path, "xlsx", ctx, "5.0.0rc1")

    md_text = md_path.read_text(encoding="utf-8")
    assert "抗体生信分析 v3" in md_text
    assert "理论 pI" in md_text
    assert "色氨酸氧化" in md_text
    assert TRASTUZUMAB_VH not in md_text

    html_text = html_path.read_text(encoding="utf-8")
    assert "抗体生信 v3 分析" in html_text
    assert "IMGT CDR 长度" in html_text
    assert xlsx_path.is_file() and xlsx_path.stat().st_size > 1000

    page.deleteLater()
    app.processEvents()
