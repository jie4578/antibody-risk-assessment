"""End-to-end tests covering all six wet-lab researcher upgrades.

1. Batch v3 screening & CDR-H3 clonotyping
2. MW, NanoDrop e280 & A280(0.1%)
3. Offline Jain 137 clinical reference traffic lights
4. 3D PDB/mmCIF Shrake-Rupley rSASA & Spatial SAP + Multi-point synthesis export
5. Wet-lab assay merge (fuzzy ID) & 2D Lead Selection scatter plot
6. Express enzyme kinetics (96-well plate, censored <LOQ/OVRFLW, MM+Profile CI, SubInh, Hill, kcat, WT compare)
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import pandas as pd
import pytest

from antibody_bio import (
    abs_01_percent_280,
    analyze_antibody_structure,
    analyze_antibody_v3,
    assess_paired_v3,
    cluster_clonotypes,
    evaluate_combo_mutation,
    export_synthesis_fasta,
    export_synthesis_xlsx,
    extinction_coefficient_280,
    molecular_weight,
)
from protein_engineering.express_kinetics import (
    compare_variants_to_wt,
    fit_express_kinetics,
    parse_96well_plate_matrix,
    parse_kinetics_table_text,
)

TRAST_VH = "EVQLVESGGGLVQPGGSLRLSCAASGFNIKDTYIHWVRQAPGKGLEWVARIYPTNGYTRYADSVKGRFTISADTSKNTAYLQMNSLRAEDTAVYYCSRWGGDGFYAMDYWGQGTLVTVSS"
TRAST_VL = "DIQMTQSPSSLSASVGDRVTITCRASQDVNTAVAWYQQKPGKAPKLLIYSASFLYSGVPSRFSGSRSGTDFTLTISSLQPEDFATYYCQQHYTTPPTFGQGTKVEIK"
SEC_VH = "EVQLVESGGGLVQPGGSLRLSCAASGFTFSNYWMNWVRQAPGKGLEWVAAINQDGSEKYYVGSVKGRFTISRDNAKNSLYLQMNSLRVEDTAVYYCVRDYYDILTDYYIHYWYFDLWGRGTLVTVSS"
SEC_VL = "EIVLTQSPGTLSLSPGERATLSCRASQSVSSSYLAWYQQKPGQAPRLLIYGASSRATGIPDRFSGSGSGTDFTLTISRLEPEDFAVYYCQQYGSSPCTFGQGTRLEIK"
# Close relative of Trastuzumab (1 aa diff in CDR-H3 -> same clonotype >= 80%)
TRAST_SISTER_VH = TRAST_VH.replace("SRWGGDGFYAMDY", "SRWGGDGFYAMEY")


def _write_synthetic_fv_pdb(path: Path) -> None:
    """Write a minimal valid PDB for Trastuzumab VH+VL where:
      - CDR2 N55 (in NG) is placed out on an exposed loop far from neighbors (high rSASA)
      - FW3 M83 is surrounded tightly by a dense cage of neighboring carbon atoms (low rSASA, buried!)
    """
    aa1_to_3 = {
        "A": "ALA", "R": "ARG", "N": "ASN", "D": "ASP", "C": "CYS",
        "E": "GLU", "Q": "GLN", "G": "GLY", "H": "HIS", "I": "ILE",
        "L": "LEU", "K": "LYS", "M": "MET", "F": "PHE", "P": "PRO",
        "S": "SER", "T": "THR", "W": "TRP", "Y": "TYR", "V": "VAL",
    }
    lines = []
    serial = 1

    def add_atom(chain: str, resnum: int, aa: str, atom_name: str, x: float, y: float, z: float, el: str):
        nonlocal serial
        res3 = aa1_to_3[aa]
        lines.append(
            f"ATOM  {serial:5d}  {atom_name:<3s} {res3:>3s} {chain}{resnum:4d}    "
            f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00 20.00          {el:>2s}"
        )
        serial += 1

    # Place VH residues spread along X, EXCEPT place M83 (idx 82) inside a tight shell of neighbors
    for idx, aa in enumerate(TRAST_VH, 1):
        if idx == 55:
            # Isolated exposed CDR2 N55 far out in solvent
            add_atom("H", idx, aa, "CA", 500.0, 500.0, 500.0, "C")
            add_atom("H", idx, aa, "CB", 501.5, 500.0, 500.0, "C")
        elif idx == 83:
            # Buried core M83 at origin (0, 0, 0)
            add_atom("H", idx, aa, "CA", 0.0, 0.0, 0.0, "C")
        elif idx in range(70, 83):
            # Pack 13 residues on a tight 2.6Å icosahedral-like cage around M83 to completely bury it
            k = idx - 70
            phi = math.acos(1.0 - 2.0 * (k + 0.5) / 13.0)
            theta = math.pi * (1.0 + math.sqrt(5.0)) * k
            r = 2.6
            x, y, z = r * math.sin(phi) * math.cos(theta), r * math.sin(phi) * math.sin(theta), r * math.cos(phi)
            add_atom("H", idx, aa, "CA", x, y, z, "C")
            add_atom("H", idx, aa, "CB", x * 1.35, y * 1.35, z * 1.35, "C")
        else:
            add_atom("H", idx, aa, "CA", 30.0 + idx * 3.8, 0.0, 0.0, "C")

    for idx, aa in enumerate(TRAST_VL, 1):
        add_atom("L", idx, aa, "CA", 30.0 + idx * 3.8, 25.0, 0.0, "C")

    lines.append("END")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_mw_nanodrop_extinction_and_jain_clinical_lights():
    assert 13000 < molecular_weight(TRAST_VH, disulfide_bonds=1) < 13400
    assert extinction_coefficient_280(TRAST_VH, disulfide_bonds=1) == (
        TRAST_VH.count("W") * 5500 + TRAST_VH.count("Y") * 1490 + 125
    )
    assert abs_01_percent_280(TRAST_VH, disulfide_bonds=1) == pytest.approx(2.700, abs=0.02)

    an_t = analyze_antibody_v3(TRAST_VH, TRAST_VL)
    cl_t = assess_paired_v3(an_t)
    assert cl_t.overall_flag == "GREEN"
    assert cl_t.green_count == 7 and cl_t.red_count == 0
    assert 24.5 < an_t.biophysics.fv_mw_da / 1000.0 < 25.2

    an_s = analyze_antibody_v3(SEC_VH, SEC_VL)
    cl_s = assess_paired_v3(an_s)
    assert cl_s.overall_flag == "RED"
    assert any("未配对半胱氨酸" in msg for msg in cl_s.hard_chemical_red_flags)


def test_clonotyping_clusters_sister_clones_and_flags_exact_duplicates():
    recs = [
        ("0", "Ab-1", "SRWGGDGFYAMDY", "VH1|VL1"),
        ("1", "Ab-1-dup", "SRWGGDGFYAMDY", "VH1|VL1"),
        ("2", "Ab-1-sister", "SRWGGDGFYAMEY", "VH2|VL1"),
        ("3", "Ab-other", "VRDYYDILTDYYIHYWYFDL", "VH3|VL3"),
    ]
    res = cluster_clonotypes(recs, identity_threshold=0.80)
    assert res["0"].clonotype_id == res["1"].clonotype_id == res["2"].clonotype_id == "CLN-001"
    assert res["0"].family_size == 3
    assert res["0"].is_representative is True
    assert res["2"].is_representative is False
    assert res["1"].exact_duplicate_of == "Ab-1"
    assert res["3"].clonotype_id == "CLN-002" and res["3"].family_size == 1


def test_3d_pdb_structure_rsasa_filters_buried_liability_and_computes_sap(tmp_path):
    pdb_path = tmp_path / "trast_fv.pdb"
    _write_synthetic_fv_pdb(pdb_path)
    s3d = analyze_antibody_structure(pdb_path, n_sphere_points=64)
    assert s3d.vh_pdb_chain == "H"
    assert s3d.vl_pdb_chain == "L"
    assert s3d.residue_count == len(TRAST_VH) + len(TRAST_VL)

    by_key = {(item.liability.chain, item.liability.motif, item.liability.start): item for item in s3d.liabilities_3d}
    ng55 = by_key[("VH", "NG", 55)]
    m83 = by_key[("VH", "M", 83)]
    assert ng55.exposure == "exposed" and ng55.rsasa >= 0.25
    assert "表面暴露" in ng55.priority_3d
    assert m83.exposure == "buried" and m83.rsasa < 0.10
    assert "内部埋藏" in m83.priority_3d
    assert math.isfinite(s3d.cdr_positive_sap_sum)


def test_combo_mutation_verification_and_synthesis_exports(tmp_path):
    combo = evaluate_combo_mutation(TRAST_VH, "N55S, D102E", chain="VH", partner_sequence=TRAST_VL)
    assert combo.diff_verification == "55:N->S; 102:D->E"
    assert combo.mutant_sequence[54] == "S" and combo.mutant_sequence[101] == "E"
    assert len(combo.removed_liabilities) == 2
    assert len(combo.added_liabilities) == 0
    assert combo.clinical_flag_before == "GREEN" and combo.clinical_flag_after == "GREEN"

    fasta_path = export_synthesis_fasta("Trast", [combo], tmp_path / "order.fasta")
    xlsx_path = export_synthesis_xlsx("Trast", [combo], tmp_path / "order.xlsx")
    fasta_txt = fasta_path.read_text(encoding="utf-8")
    assert ">Trast_WT|VH|" in fasta_txt and ">Trast_N55S+D102E|VH|diffs=55:N->S; 102:D->E" in fasta_txt
    df = pd.read_excel(xlsx_path)
    assert len(df) == 2 and df.iloc[1]["Verified_Diffs_vs_WT"] == "55:N->S; 102:D->E"


def test_express_kinetics_plate_censored_models_kcat_profile_ci_and_wt_compare():
    sig = "1\t2\t3\t4\t5\t6\t7\t8\nA\t0.10\t0.55\t1.12\t1.75\t2.62\t3.41\t4.12\t4.53\nB\t0.10\t1.20\t2.35\t3.50\t5.05\t6.30\t7.25\tOVRFLW"
    lay = "1\t2\t3\t4\t5\t6\t7\t8\nA\tBLANK\tWT:2\tWT:5\tWT:10\tWT:20\tWT:40\tWT:80\tWT:160\nB\tBLANK\tM1:2\tM1:5\tM1:10\tM1:20\tM1:40\tM1:80\tM1:160"
    grouped, cens = parse_96well_plate_matrix(sig, lay)
    assert len(cens) == 1 and cens[0].raw_value == "OVRFLW"
    fits = [
        fit_express_kinetics(s, v, variant=var, enzyme_conc=10.0, enzyme_unit="nM", n_censored=sum(c.variant == var for c in cens))
        for var, (s, v) in grouped.items()
    ]
    comp = compare_variants_to_wt(fits, "WT")
    by_var = {r.variant: r for r in comp}
    assert by_var["WT"].is_wt and by_var["WT"].fold_kcat_km_vs_wt == pytest.approx(1.0)
    assert by_var["M1"].fold_kcat_km_vs_wt > 2.0
    assert by_var["WT"].kcat_s_inv > 7.0 and by_var["WT"].km_ci_text.startswith("[")

    # Substrate inhibition + Hill models
    s_vals = [1, 2, 5, 10, 20, 50, 100, 200, 500]
    v_inh = [10.0 * x / (5.0 + x * (1.0 + x / 80.0)) for x in s_vals]
    f_inh = fit_express_kinetics(s_vals, v_inh, model="substrate_inhibition")
    assert f_inh.vmax == pytest.approx(10.0, rel=1e-2)
    assert f_inh.extra_param_value == pytest.approx(80.0, rel=1e-2)

    v_hill = [12.0 * (x ** 2.2) / (15.0 ** 2.2 + x ** 2.2) for x in s_vals]
    f_hill = fit_express_kinetics(s_vals, v_hill, model="hill")
    assert f_hill.extra_param_name == "n_Hill" and f_hill.extra_param_value == pytest.approx(2.2, rel=1e-2)


def test_desktop_ui_integration_for_all_six_wetlab_upgrades(tmp_path):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from desktop.main_window import MainWindow
    from desktop.batch_adapter import analyze_file

    app = QApplication.instance() or QApplication([])
    win = MainWindow()

    # 1+2+3+4A: Single analysis shows MW/e280, clinical lights, and 3D PDB rSASA table while preserving 5 tabs
    assert win.single.result_tabs.count() == 5
    win.single.set_input("Trastuzumab", TRAST_VH, analyze=True, vl_sequence=TRAST_VL)
    assert "MW =" in win.single.v3_biophysics.text()
    assert "NanoDrop A280" in win.single.v3_biophysics.text()
    assert win.single.v3_clinical_table.rowCount() == 7

    pdb_path = tmp_path / "trast.pdb"
    _write_synthetic_fv_pdb(pdb_path)
    win.single._structure_done(analyze_antibody_structure(pdb_path, n_sphere_points=48), win.single._struct_generation)
    assert win.single.struct_table.rowCount() > 0
    assert "内部埋藏" in win.single.struct_summary.text()

    # 1+5: Batch v3 clonotyping + wet-lab assay merge + 2D Lead scatter + dual-chain transfer
    batch_csv = tmp_path / "clones.csv"
    pd.DataFrame([
        {"antibody_id": "Ab-01", "VH": TRAST_VH, "VL": TRAST_VL},
        {"antibody_id": "Ab-02", "VH": TRAST_SISTER_VH, "VL": TRAST_VL},
        {"antibody_id": "Ab-03", "VH": SEC_VH, "VL": SEC_VL},
    ]).to_csv(batch_csv, index=False)
    assay_csv = tmp_path / "wetlab.csv"
    pd.DataFrame([
        {"Clone": "AB01", "HEK_Titer_mgL": 120.5, "HIC_RT_min": 8.2},
        {"Clone": "ab_02", "HEK_Titer_mgL": 115.0, "HIC_RT_min": 8.4},
        {"Clone": "AB-03", "HEK_Titer_mgL": 42.0, "HIC_RT_min": 11.9},
    ]).to_csv(assay_csv, index=False)

    batch_page = win.stack.widget(1)
    batch_page._done(analyze_file(batch_csv))
    assert batch_page.v3_table.rowCount() == 3
    batch_page.rep_only_check.setChecked(True)
    assert batch_page.v3_table.rowCount() == 2  # Ab-01 & Ab-02 collapsed to 1 family representative!
    batch_page.rep_only_check.setChecked(False)
    batch_page.merge_assay_path(str(assay_csv))
    assert "匹配 3/3" in batch_page.lead_status.text()
    assert len(batch_page.lead_plot._points) == 3

    # Dual-chain transfer from Batch to Single
    batch_page.table.selectRow(0)
    batch_page.open_in_single()
    assert win.single.vl_sequence.toPlainText().strip() != ""

    # 4B: Multi-point combo mutation & synthesis order table in MutationPage
    win.mutation.load_sequence("Trastuzumab", TRAST_VH, "VH", vh_sequence=TRAST_VH, vl_sequence=TRAST_VL)
    win.mutation.combo_input.setText("N55S, D102E")
    win.mutation.evaluate_combo()
    assert "55:N->S; 102:D->E" in win.mutation.combo_status.text()
    win.mutation.add_combo_order()
    assert win.mutation.combo_table.rowCount() == 1
    assert win.mutation.export_fasta_button.isEnabled()

    # 6: Protein Engineering defaults to Express Kinetics, keeps clean 2-track tabs, and switches without overflow/errors
    pe = win.protein_engineering
    assert pe.tabs.count() == 2
    assert pe.tabs.currentWidget() is pe.express_panel
    assert pe.audit_tabs.count() == 5
    pe.tabs.setCurrentWidget(pe.audit_page)
    pe.audit_tabs.setCurrentIndex(4)
    pe._fit_current_tab()
    pe.tabs.setCurrentWidget(pe.express_panel)
    pe._fit_current_tab()
    pe.express_panel._load_wt_demo()
    assert pe.express_panel.table.rowCount() == 3
    assert "排" in pe.express_panel.status.text()  # OVRFLW censored point flagged
    pe.express_panel._load_plate_demo()
    assert pe.express_panel.table.rowCount() == 2

    win.deleteLater()
    app.processEvents()
