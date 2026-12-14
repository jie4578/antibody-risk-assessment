"""Compare frozen_v1 (fixed CDR + basic motifs) vs antibody_bio v3 on real clinical datasets.

Strictly read-only against local processed CSVs:
  - validation/data/processed/jain_137.csv          (137 clinical mAbs x 12 assays)
  - validation/data/processed/aintibody_2026.csv    (476 primary unique mAbs x 5 assays)

Does not modify frozen_v1, historical Phase 4/5/8 outputs, or train any ML model.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Dict, List

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from antibody_bio import analyze_antibody_v3, segment_antibody_chain

JAIN_ASSAYS = [
    "HEK Titer (mg/L)",
    "Fab Tm by DSF (°C)",
    "SGAC-SINS AS100 ((NH4)2SO4 mM)",
    "HIC Retention Time (Min)a",
    "SMAC Retention Time (Min)a",
    "Slope for Accelerated Stability",
    "Poly-Specificity Reagent (PSR) SMP Score (0-1)",
    "Affinity-Capture Self-Interaction Nanoparticle Spectroscopy (AC-SINS) ∆λmax (nm) Average",
    "CIC Retention Time (Min)",
    "CSI-BLI Delta Response (nm)",
    "ELISA",
    "BVP ELISA",
]

AINTIBODY_ASSAYS = [
    "Tm, C",
    "Tagg, C",
    "HIC RT in gradient (min)",
    "average BVP score",
    "average dPW",
]


def bh_fdr(pvalues: np.ndarray) -> np.ndarray:
    """Benjamini-Hochberg FDR q-values."""
    p = np.asarray(pvalues, dtype=float)
    q = np.full_like(p, np.nan)
    valid = np.isfinite(p)
    pv = p[valid]
    m = len(pv)
    if m == 0:
        return q
    order = np.argsort(pv)
    ranked = pv[order]
    adj = np.minimum.accumulate((ranked * m / np.arange(1, m + 1))[::-1])[::-1]
    adj = np.clip(adj, 0.0, 1.0)
    out = np.empty_like(pv)
    out[order] = adj
    q[valid] = out
    return q


def extract_v3_row(vh: str, vl: str) -> Dict[str, float]:
    res = analyze_antibody_v3(vh, vl)
    bp = res.biophysics
    all_liab = res.all_liabilities
    cdr_liab = [h for h in all_liab if h.in_cdr]

    def cnt(items, cat: str) -> int:
        return sum(1 for h in items if h.category == cat)

    return {
        # Biophysical descriptors (deterministic, no ML)
        "fv_pi": bp.fv_pi,
        "vh_pi": bp.vh.pi,
        "vl_pi": bp.vl.pi,
        "fv_net_charge_ph74": bp.fv_net_charge_ph74,
        "fv_net_charge_ph60": bp.fv_net_charge_ph60,
        "vh_net_charge_ph74": bp.vh.net_charge_ph74,
        "vl_net_charge_ph74": bp.vl.net_charge_ph74,
        "fv_csp_ph74": bp.fv_csp_ph74,
        "fv_csp_ph60": bp.fv_csp_ph60,
        "fv_charge_diff_ph74": bp.fv_charge_diff_ph74,
        "fv_gravy": bp.fv_gravy,
        "cdr_net_charge_ph74": bp.cdr_net_charge_ph74,
        "cdr_pos_count": float(bp.cdr_pos_count),
        "cdr_neg_count": float(bp.cdr_neg_count),
        "vh_cdr_net_charge_ph74": bp.vh.cdr_net_charge_ph74,
        "vl_cdr_net_charge_ph74": bp.vl.cdr_net_charge_ph74,
        "cdr_gravy": bp.cdr_gravy,
        "vh_cdr_gravy": bp.vh.cdr_gravy,
        "vl_cdr_gravy": bp.vl.cdr_gravy,
        "cdr_aromatic_fraction": bp.cdr_aromatic_fraction,
        "cdr_aromatic_count": float(bp.cdr_aromatic_count),
        "cdr_max_hydro_patch5": bp.cdr_max_hydro_patch5,
        "cdr_max_pos_patch5": float(bp.cdr_max_pos_patch5),
        "cdr_h3_length": float(bp.cdr_h3_length),
        "cdr_l3_length": float(bp.cdr_l3_length),
        "total_cdr_length": float(bp.total_cdr_length),
        # Expanded v3 chemical liabilities (IMGT-anchor CDR aware)
        "v3_cdr_high_liab_count": float(sum(1 for h in cdr_liab if h.severity == "high")),
        "v3_cdr_total_liab_count": float(len(cdr_liab)),
        "v3_cdr_trp_ox": float(cnt(cdr_liab, "trp_oxidation")),
        "v3_all_trp_ox": float(cnt(all_liab, "trp_oxidation")),
        "v3_cdr_met_ox": float(cnt(cdr_liab, "met_oxidation")),
        "v3_all_met_ox": float(cnt(all_liab, "met_oxidation")),
        "v3_cdr_deamidation": float(cnt(cdr_liab, "deamidation")),
        "v3_cdr_isomerization": float(cnt(cdr_liab, "isomerization")),
        "v3_unpaired_cys": float(cnt(all_liab, "unpaired_cys")),
        "v3_acid_cleavage_dp": float(cnt(all_liab, "acid_cleavage")),
        "v3_nglyco": float(cnt(all_liab, "n_glycosylation")),
    }


def run_spearman_table(df_feat: pd.DataFrame, df_assay: pd.DataFrame, assays: List[str]) -> pd.DataFrame:
    rows = []
    for feat in df_feat.columns:
        x = pd.to_numeric(df_feat[feat], errors="coerce")
        for assay in assays:
            if assay not in df_assay.columns:
                continue
            y = pd.to_numeric(df_assay[assay], errors="coerce")
            mask = x.notna() & y.notna()
            n = int(mask.sum())
            if n < 10 or x[mask].nunique() < 2 or y[mask].nunique() < 2:
                continue
            rho, pval = spearmanr(x[mask], y[mask])
            rows.append({
                "feature": feat,
                "assay": assay,
                "rho": float(rho),
                "abs_rho": abs(float(rho)),
                "p": float(pval),
                "n": n,
            })
    res = pd.DataFrame(rows)
    res["q"] = bh_fdr(res["p"].to_numpy())
    return res.sort_values(["q", "p", "abs_rho"], ascending=[True, True, False]).reset_index(drop=True)


def check_segmentation_accuracy() -> None:
    print("=== 1. IMGT-Anchor Segmentation Verification ===")
    jain = pd.read_csv(ROOT / "validation/data/processed/jain_137.csv")
    vh_ok = sum(segment_antibody_chain(s).segmented for s in jain["VH"])
    vl_ok = sum(segment_antibody_chain(s).segmented for s in jain["VL"])
    vh_t = sum(segment_antibody_chain(s).chain_type == "VH" for s in jain["VH"])
    vl_t = sum(
        segment_antibody_chain(s).chain_type == ("VK" if lc == "kappa" else "VL")
        for s, lc in zip(jain["VL"], jain["Light chain class"])
    )
    print(f"Jain 2017 (274 chains): VH segmented={vh_ok}/137 (type={vh_t}/137), VL segmented={vl_ok}/137 (VK/VL exact={vl_t}/137)")

    aint = pd.read_csv(ROOT / "validation/data/processed/aintibody_2026.csv").drop_duplicates(subset=["VH", "VL"])
    for chain, col, pfx in [("VH", "VH", "heavy"), ("VL", "VL", "light")]:
        sub = aint.dropna(subset=[f"{r}_aa_{pfx}" for r in ("fwr1", "cdr1", "fwr2", "cdr2", "fwr3", "cdr3", "fwr4")])
        seg_n = 0
        exact = {k: 0 for k in ("FR1", "CDR1", "FR2", "CDR2", "FR3", "CDR3", "FR4")}
        for _, r in sub.iterrows():
            s = segment_antibody_chain(r[col])
            if not s.segmented:
                continue
            seg_n += 1
            for k, gcol in (("FR1", "fwr1"), ("CDR1", "cdr1"), ("FR2", "fwr2"), ("CDR2", "cdr2"), ("FR3", "fwr3"), ("CDR3", "cdr3"), ("FR4", "fwr4")):
                gt = str(r[f"{gcol}_aa_{pfx}"])
                pred = s.region_seq(k)
                if chain == "VL" and k == "CDR2":
                    ok = pred == gt[:3]
                elif chain == "VL" and k == "FR3":
                    ok = pred.endswith(gt) and len(pred) == len(gt) + 4
                else:
                    ok = pred == gt
                if ok:
                    exact[k] += 1
        print(f"AIntibody {chain} (N={len(sub)}): segmented={seg_n}/{len(sub)} | exact={exact}")


def main() -> None:
    check_segmentation_accuracy()

    print("\n=== 2. Jain 2017 (N=137 clinical mAbs x 12 assays): v1 vs v3 ===")
    jain = pd.read_csv(ROOT / "validation/data/processed/jain_137.csv")
    v1_jain = pd.read_csv(ROOT / "validation/data/benchmark/jain_spearman_results.csv")
    v1_sig = int((v1_jain["q"] < 0.05).sum()) if "q" in v1_jain.columns else 0
    v1_max = float(v1_jain["rho"].abs().max()) if "rho" in v1_jain.columns else float("nan")
    print(f"Historical frozen_v1: FDR q<0.05 = {v1_sig} / {len(v1_jain)}, max |rho| = {v1_max:.4f}")

    v3_jain_feats = pd.DataFrame([extract_v3_row(vh, vl) for vh, vl in zip(jain["VH"], jain["VL"])])
    v3_jain_res = run_spearman_table(v3_jain_feats, jain, JAIN_ASSAYS)
    sig_j = v3_jain_res[v3_jain_res["q"] < 0.05]
    mod_j = v3_jain_res[v3_jain_res["abs_rho"] >= 0.40]
    print(f"New antibody_bio v3 : FDR q<0.05 = {len(sig_j)} / {len(v3_jain_res)}, |rho|>=0.40 = {len(mod_j)}, max |rho| = {v3_jain_res['abs_rho'].max():.4f}")
    print("\nTop 15 Jain 2017 associations (v3):")
    print(v3_jain_res.head(15)[["feature", "assay", "rho", "p", "q", "n"]].to_string(index=False))

    print("\nBest v3 feature per Jain assay:")
    best_per_assay = v3_jain_res.sort_values("abs_rho", ascending=False).groupby("assay", as_index=False).first()
    print(best_per_assay.sort_values("abs_rho", ascending=False)[["assay", "feature", "rho", "q", "n"]].to_string(index=False))

    print("\n=== 3. AIntibody 2026 Primary Unique Population (N=476 x 5 assays): v3 ===")
    pop = pd.read_csv(ROOT / "validation/data/external_validation/aintibody_primary_population.csv")
    v3_aint_feats = pd.DataFrame([extract_v3_row(vh, vl) for vh, vl in zip(pop["VH"], pop["VL"])])
    # Map assay column names present in primary population
    avail_assays = [c for c in pop.columns if c in ("Tm", "Tagg", "HIC", "BVP", "AC-SINS", *AINTIBODY_ASSAYS)]
    v3_aint_res = run_spearman_table(v3_aint_feats, pop, avail_assays)
    sig_a = v3_aint_res[v3_aint_res["q"] < 0.05]
    print(f"AIntibody v3 (assays={avail_assays}): FDR q<0.05 = {len(sig_a)} / {len(v3_aint_res)}, max |rho| = {v3_aint_res['abs_rho'].max():.4f}")
    print("\nTop 15 AIntibody associations (v3):")
    print(v3_aint_res.head(15)[["feature", "assay", "rho", "p", "q", "n"]].to_string(index=False))

    print("\nBest v3 feature per AIntibody assay:")
    best_a = v3_aint_res.sort_values("abs_rho", ascending=False).groupby("assay", as_index=False).first()
    print(best_a.sort_values("abs_rho", ascending=False)[["assay", "feature", "rho", "q", "n"]].to_string(index=False))


if __name__ == "__main__":
    main()
