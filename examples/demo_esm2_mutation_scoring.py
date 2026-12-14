"""Zero-shot ESM2 Masked Marginal mutation scoring & de-risking demonstration.

Runs three real-data checks locally using cached facebook/esm2_t30_150M_UR50D:
  1. Structural conservation check on Trastuzumab VH (anchors vs FR vs CDR).
  2. Liability de-risking saturation scan on:
     - Trastuzumab VH CDR-H2 deamidation hotspot (NG @ 55-56)
     - Secukinumab VL CDR-L3 unpaired free cysteine (C @ 97)
  3. Zero-shot evolutionary LLR vs REAL wet-lab measurements on AIntibody
     Challenge 1 mutants of the Parental antibody (Tm, Tagg, HIC, BVP, AC-SINS, KD).

Note: Strictly zero-shot (no model fitting, no label training). Does not modify
any frozen Phase 4/5/8 files or benchmarks.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import time

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from antibody_bio import ESM2MutationScorer, analyze_chain_v3

TRASTUZUMAB_VH = (
    "EVQLVESGGGLVQPGGSLRLSCAASGFNIKDTYIHWVRQAPGKGLEWVARIYPTNGYTRYADSVKGRFTISADTSKNTAYLQMNSLRAEDTAVYYCSRWGGDGFYAMDYWGQGTLVTVSS"
)
SECUKINUMAB_VL = (
    "EIVLTQSPGTLSLSPGERATLSCRASQSVSSSYLAWYQQKPGQAPRLLIYGASSRATGIPDRFSGSGSGTDFTLTISRLEPEDFAVYYCQQYGSSPCTFGQGTRLEIK"
)


def run_conservation_check(scorer: ESM2MutationScorer) -> None:
    print("=== 1. Immunoglobulin Fold Conservation Check (Trastuzumab VH) ===")
    an = analyze_chain_v3(TRASTUZUMAB_VH, chain_label="VH")
    anchors = an.segmentation.anchors
    assert anchors is not None
    anchor_pos = {
        "C23": anchors.c23 + 1,
        "W41": anchors.w41 + 1,
        "C104": anchors.c104 + 1,
        "W118": anchors.j118 + 1,
    }
    # Sample canonical anchors + representative FR and CDR sites
    all_positions = list(range(1, len(TRASTUZUMAB_VH) + 1))
    t0 = time.perf_counter()
    profiles = scorer.profile_sites(TRASTUZUMAB_VH, all_positions)
    print(f"Full 120-aa saturation scan completed in {time.perf_counter() - t0:.2f}s")

    print("Canonical structural anchors (should be ultra-conserved, entropy ~0, LLR strongly negative):")
    for name, pos in anchor_pos.items():
        p = profiles[pos]
        mean_mut_llr = np.mean([v for aa, v in p.llrs.items() if aa != p.wt])
        print(f"  {name:4s} ({p.wt}{pos:3d}, {p.region}): entropy={p.entropy_bits:.3f} bits | WT prob={p.wt_prob:.3f} | mean mut LLR={mean_mut_llr:+.2f}")

    for group_name, regions in (("Framework (FR1-FR4)", {"FR1", "FR2", "FR3", "FR4"}), ("CDR loops (CDR1-CDR3)", {"CDR1", "CDR2", "CDR3"})):
        ents = [p.entropy_bits for p in profiles.values() if p.region in regions]
        mean_llrs = [
            float(np.mean([v for aa, v in p.llrs.items() if aa != p.wt]))
            for p in profiles.values()
            if p.region in regions
        ]
        print(f"  {group_name:22s}: mean entropy={np.mean(ents):.3f} bits | mean mut LLR={np.mean(mean_llrs):+.2f}")


def run_derisking_cases(scorer: ESM2MutationScorer) -> None:
    print("\n=== 2. Liability De-Risking Saturation Scan ===")

    # Case A: Trastuzumab VH NG deamidation (pos 55-56, CDR2)
    an_trast = analyze_chain_v3(TRASTUZUMAB_VH, chain_label="VH")
    ng_hit = next(h for h in an_trast.liabilities if h.category == "deamidation" and h.motif == "NG")
    print(f"\nCase A: Trastuzumab VH {ng_hit.category} ({ng_hit.motif}@{ng_hit.start}-{ng_hit.end}, {ng_hit.region})")
    cands = scorer.scan_liability_derisking(TRASTUZUMAB_VH, ng_hit, top_k=0)
    print("  Top 8 CLEAN de-risking candidates (eliminates NG, introduces NO new high/medium liability):")
    for c in [x for x in cands if x.clean_derisk][:8]:
        print(f"    {c.mutation:6s} | LLR={c.llr:+.3f} ({c.tolerance_tier:10s}) | dQ={c.delta_net_charge_ph74:+.2f} | dGRAVY={c.delta_gravy:+.4f}")
    print("  Examples AUTOMATICALLY CAUGHT introducing a new liability trap (despite high LLR!):")
    traps = [x for x in cands if x.target_resolved and not x.clean_derisk]
    for c in sorted(traps, key=lambda x: x.llr, reverse=True)[:5]:
        print(f"    {c.mutation:6s} | LLR={c.llr:+.3f} | NEW TRAP: {', '.join(c.new_liabilities)}")

    # Case B: Secukinumab VL unpaired free Cys (CDR3)
    an_sec = analyze_chain_v3(SECUKINUMAB_VL, chain_label="VL")
    cys_hit = next(h for h in an_sec.liabilities if h.category == "unpaired_cys")
    print(f"\nCase B: Secukinumab VL {cys_hit.category} ({cys_hit.motif}@{cys_hit.start}, {cys_hit.region})")
    cands_c = scorer.scan_liability_derisking(SECUKINUMAB_VL, cys_hit, top_k=8)
    for c in cands_c:
        flag = "CLEAN" if c.clean_derisk else f"TRAP({','.join(c.new_liabilities)})"
        print(f"    {c.mutation:6s} | LLR={c.llr:+.3f} ({c.tolerance_tier:10s}) | dQ={c.delta_net_charge_ph74:+.2f} | {flag}")


def run_aintibody_challenge1_zeroshot(scorer: ESM2MutationScorer) -> None:
    print("\n=== 3. Zero-Shot ESM2 LLR vs Real Wet-Lab Measurements (AIntibody Challenge 1) ===")
    df = pd.read_csv(ROOT / "validation/data/processed/aintibody_2026.csv")
    ch1 = df[df["challenge"] == 1.0].dropna(subset=["VH", "VL"]).drop_duplicates(subset=["VH", "VL"]).copy()
    parental = ch1[ch1["antibody_id"] == "Parental"].iloc[0]
    p_vh, p_vl = str(parental["VH"]).strip().upper(), str(parental["VL"]).strip().upper()

    # Keep same-length mutational variants of Parental (Hamming distance >= 1)
    same_len = ch1[(ch1["VH"].str.len() == len(p_vh)) & (ch1["VL"].str.len() == len(p_vl))].copy()

    # Collect union of all mutated sites across Challenge 1 to score fast via Parental masked marginals
    vh_sites, vl_sites = set(), set()
    mut_records = []
    for idx, r in same_len.iterrows():
        vh, vl = str(r["VH"]).strip().upper(), str(r["VL"]).strip().upper()
        vh_diffs = [(i + 1, p_vh[i], vh[i]) for i in range(len(p_vh)) if vh[i] != p_vh[i]]
        vl_diffs = [(i + 1, p_vl[i], vl[i]) for i in range(len(p_vl)) if vl[i] != p_vl[i]]
        if not vh_diffs and not vl_diffs:
            continue
        vh_sites.update(pos for pos, _, _ in vh_diffs)
        vl_sites.update(pos for pos, _, _ in vl_diffs)
        mut_records.append((idx, vh_diffs, vl_diffs))

    t0 = time.perf_counter()
    vh_prof = scorer.profile_sites(p_vh, vh_sites)
    vl_prof = scorer.profile_sites(p_vl, vl_sites)
    print(f"Scored {len(mut_records)} real Challenge-1 mutants ({len(vh_sites)} VH sites, {len(vl_sites)} VL sites) in {time.perf_counter() - t0:.2f}s")

    rows = []
    for idx, vh_diffs, vl_diffs in mut_records:
        r = same_len.loc[idx]
        llr_vh = sum(vh_prof[pos].llrs[mut] for pos, _, mut in vh_diffs)
        llr_vl = sum(vl_prof[pos].llrs[mut] for pos, _, mut in vl_diffs)
        n_mut = len(vh_diffs) + len(vl_diffs)
        kd_val = pd.to_numeric(r["Mean KD (M)"], errors="coerce")
        rows.append({
            "n_mut": n_mut,
            "llr_total": llr_vh + llr_vl,
            "llr_per_mut": (llr_vh + llr_vl) / n_mut,
            "Tm": pd.to_numeric(r["Tm, C"], errors="coerce"),
            "Tagg": pd.to_numeric(r["Tagg, C"], errors="coerce"),
            "HIC": pd.to_numeric(r["HIC RT in gradient (min)"], errors="coerce"),
            "BVP": pd.to_numeric(r["average BVP score"], errors="coerce"),
            "AC_SINS": pd.to_numeric(r["average dPW"], errors="coerce"),
            "neg_log10_KD": (-np.log10(kd_val) if pd.notna(kd_val) and kd_val > 0 else np.nan),
        })
    res_df = pd.DataFrame(rows)

    for subset_name, sub in (("All same-length mutants", res_df), ("Close mutants (1-5 substitutions)", res_df[res_df["n_mut"] <= 5])):
        print(f"\n  [{subset_name}, N={len(sub)}]")
        for col, desc in (
            ("Tm", "Thermal stability Tm (higher=better)"),
            ("Tagg", "Aggregation onset Tagg (higher=better)"),
            ("HIC", "Hydrophobicity HIC RT (lower=better)"),
            ("BVP", "Polyreactivity BVP (lower=better)"),
            ("AC_SINS", "Self-interaction AC-SINS (lower=better)"),
            ("neg_log10_KD", "Antigen affinity -log10(KD) (higher=tighter)"),
        ):
            m = sub["llr_total"].notna() & sub[col].notna()
            if m.sum() < 10:
                continue
            rho_tot, p_tot = spearmanr(sub.loc[m, "llr_total"], sub.loc[m, col])
            rho_avg, p_avg = spearmanr(sub.loc[m, "llr_per_mut"], sub.loc[m, col])
            print(f"    {desc:46s} | N={int(m.sum()):3d} | total_LLR rho={rho_tot:+.3f} (p={p_tot:.2e}) | avg_LLR rho={rho_avg:+.3f} (p={p_avg:.2e})")


def main() -> None:
    scorer = ESM2MutationScorer(local_files_only=True, batch_size=16)
    run_conservation_check(scorer)
    run_derisking_cases(scorer)
    run_aintibody_challenge1_zeroshot(scorer)


if __name__ == "__main__":
    main()
