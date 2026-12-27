# BioResearch Workbench

[![CI](https://github.com/jie4578/antibody-risk-assessment/actions/workflows/ci.yml/badge.svg)](https://github.com/jie4578/antibody-risk-assessment/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/jie4578/antibody-risk-assessment?color=087772)](https://github.com/jie4578/antibody-risk-assessment/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Local-first research workbench for antibody developability and protein engineering** (`v5.0.0`)

Combines **antibody bioinformatics (`IMGT` anchor segmentation, MW/NanoDrop ε₂₈₀, offline Jain 137 clinical traffic lights, pure-Python 3D PDB/mmCIF rSASA & SAP)**, **batch CDR-H3 clonotyping with wet-lab assay merging & interactive 2D lead scatter**, **zero-shot `ESM2-150M` mutation de-risking & combo synthesis order export**, **leakage-audited ML benchmarks**, **express 96-well & audit-grade enzyme kinetics fitting**, and **traceable multi-format report exports** inside a single PySide6 desktop application. Built for research decision support, not clinical diagnosis or wet-lab replacement.

[中文](README.md) · [Portfolio & Interview Guide](docs/product/PROJECT_PORTFOLIO.md) · [Architecture](docs/product/SYSTEM_ARCHITECTURE.md) · [Delivery Status](docs/product/DELIVERY_STATUS.md)

![BioResearch Workbench 5-Step Walkthrough](docs/product/images/demo_showcase.gif)

<details>
<summary>View 4 full-resolution workflow screenshots (Jain-137 clinical flags, 2D Lead scatter, ESM2 de-risking & combo synthesis, Express kinetics)</summary>

| Single Analysis v3: IMGT, MW/NanoDrop ε₂₈₀ & Jain-137 Clinical Lights | Batch Clonotyping & Wet-Lab 2D Lead Scatter (Jain-137 PSR) |
| :---: | :---: |
| ![Single Analysis v3](docs/product/images/v3_clinical_lights.jpg) | ![Batch 2D Lead Scatter](docs/product/images/batch_lead_scatter.jpg) |

| ESM2-150M Zero-Shot De-Risking (Catches N55D→DG) & Combo Synthesis | Express Wet-Lab Enzyme Kinetics (Wilks 95% Profile CI & WT Comparison) |
| :---: | :---: |
| ![ESM2 De-Risking](docs/product/images/esm2_derisking.jpg) | ![Express Enzyme Kinetics](docs/product/images/express_kinetics.jpg) |

</details>

---

## Key Scientific & Engineering Highlights

1. **Antibody Bioinformatics v3 ([`antibody_bio/`](antibody_bio/)) — Real Clinical Biophysical Signal (Zero ML Training)**
   * **Pure-Python IMGT-anchor chain typing & 7-region segmentation** (`C23 / W41 / C104 / W118-F118`, no HMMER/C-compiler setup on Windows): **100% (274/274)** segmentation and **100% VH / Vκ / Vλ** typing across all 137 clinical mAbs in Jain 2017; **99.4% VH / 100% VL** across 1,372 unique chains in AIntibody 2026 (99.7%–100% exact residue match).
   * **Wet-lab biochemistry, offline Jain 137 clinical lights & 3D structure rSASA/SAP**: exact ExPASy/Pace (1995) MW (Da/kDa), NanoDrop `ε₂₈₀`, and `A280 (0.1%)`; offline TAP-style 🟢/🟡/🔴 clinical reference lights calibrated from Jain 137 plus hard CMC flags; pure-Python+NumPy PDB/mmCIF Shrake–Rupley rSASA (Tien 2013) to downgrade buried 1D false positives alongside 5Å Spatial Aggregation Propensity (SAP) and 10Å CDR surface charge patches ([`clinical_ref.py`](antibody_bio/clinical_ref.py), [`structure_3d.py`](antibody_bio/structure_3d.py)).
   * **Batch CDR-H3 clonotyping & wet-lab 2D lead selection**: clusters clone families by CDR-H3 length + ≥80% identity (recovering 4 clinical sister pairs in Jain 137), flags exact duplicates, fuzzy-merges external assay CSV/XLSX tables (Titer/SEC/Tm/HIC/KD), and renders an interactive Qt 2D lead scatter plot ([`clonotype.py`](antibody_bio/clonotype.py), [`lead_scatter.py`](desktop/widgets/lead_scatter.py)).
   * **Empirical lift over fixed-index `frozen_v1`** ([`examples/benchmark_v1_vs_v3.py`](examples/benchmark_v1_vs_v3.py)): on **Jain 2017** (137 clinical mAbs × 12 assays), FDR-significant associations (`q < 0.05`) jump from **0 / 576** (`frozen_v1`) to **64 / 444** across **10 / 12** assays (PSR vs `fv_net_charge_ph60` ρ=+0.386; HIC vs `cdr_aromatic_count` ρ=+0.357; HEK titer vs `vl_cdr_net_charge` ρ=-0.313). On **AIntibody** (N=427), the single zero-training feature `cdr_aromatic_count` reaches **Spearman ρ = +0.6456 (p = 1.0×10⁻⁵¹)** with HIC.

2. **Zero-Shot ESM2 Mutation De-Risking & Combo Synthesis Ordering ([`antibody_bio/mutation_scoring.py`](antibody_bio/mutation_scoring.py), [`combo_mutation.py`](antibody_bio/combo_mutation.py))**
   * Computes **Masked Marginal Log-Likelihood Ratios (LLR)** and site Shannon entropy using local `facebook/esm2_t30_150M_UR50D` (no fine-tuning).
   * Scans all 19 single-point substitutions across a liability motif while automatically catching newly introduced chemical traps (e.g., on Trastuzumab `NG@55-56`, surfaces clean `N55S (+2.713)` / `N55T (+1.652)` and catches high-LLR `N55D (+1.664)` because it creates `DG` isomerization; on Secukinumab CDR-L3 free `C97`, recommends canonical `C97L/I/V/F/P`).
   * Supports multi-point combo evaluation (`N55S, D102E` / `N55S+M83L`) with independent WT→Mut diff verification and synthesis-ready FASTA + Excel order sheet export.
   * **Real mutant validation (AIntibody Challenge 1, [`examples/demo_esm2_mutation_scoring.py`](examples/demo_esm2_mutation_scoring.py))**: on close variants (1–5 substitutions, N=53), zero-shot `total_LLR` correlates with experimental antigen affinity `-log10(KD)` at **Spearman ρ = +0.496 (p = 1.6×10⁻⁴)** while revealing a realistic affinity–hydrophobicity tradeoff (HIC ρ=+0.328).

3. **Leakage-Audited ML Benchmark & External Holdout ([`validation/`](validation/README.md))**
   * One-time sealed TEST evaluation on AIntibody: `ESM2 + Ridge` achieves internal HIC Spearman ρ = `0.834662`, R² = `0.625834` (N=72); poorly calibrated endpoints (`Tm / Tagg / BVP`, R² < 0) are intentionally excluded from runtime.
   * Residual similarity audit showed `84/95` TEST pairs had ≥0.90 paired-min sequence identity to TRAIN. In the independent cross-source **GDPa3** blind test (**N=79**), HIC rank association dropped to **Spearman ρ = `0.231901` (95% bootstrap CI `[0.005418, 0.437591]`)** — explicitly documenting that `family-independent` generalization is not established.

4. **Express & Audit-Grade Enzyme Kinetics + Desktop Workflow ([`protein_engineering/`](protein_engineering/), [`desktop/`](desktop/))**
   * **Express wet-lab kinetics panel** ([`express_kinetics.py`](protein_engineering/express_kinetics.py)): paste TSV/CSV or 96-well plate signal+layout matrices, auto-exclude censored readouts (`<LOQ`, `OVRFLW`), fit Michaelis–Menten (with Wilks χ²(1) 95% profile-likelihood CIs), Substrate Inhibition (`Ki`), and Hill (`n_H`) models, compute exact `kcat (s⁻¹)` and `kcat/Km (M⁻¹s⁻¹)`, compare mutants vs WT fold-change, and export XLSX.
   * **Audit-grade pipeline**: SQLite v3 provenance, explicit-window C.1 initial rates, analytical-Jacobian C.2A Michaelis–Menten fitting (rejecting extreme-coverage fits even at R²=1), and C.2B profile-likelihood identifiability API.
   * 8-page PySide6 workbench with Europe PMC/PubMed citation validation, read-only BioLab/literature adapters, case handoff & file verification ([V5.0 guide](docs/V5.0.md)), privacy-preserving `.biocase.json` persistence, and Word / Excel / offline HTML slide / Markdown exports carrying `antibody_bio v3` results.

---

## Quick Start

**Zero-CLI Windows setup (no Git/terminal needed):**
1. Install Python 3.10+ (3.12 recommended) from [python.org/downloads](https://www.python.org/downloads/) with **"Add python.exe to PATH"** checked.
2. Click **`<> Code` → `Download ZIP`** on this page and extract the folder.
3. Double-click **[`一键安装并启动.bat`](一键安装并启动.bat)** — it automatically creates `.venv`, installs `.[desktop]` (with automatic Tsinghua PyPI mirror fallback if needed), and launches the desktop workbench.

**Developer CLI setup:**
```powershell
git clone https://github.com/jie4578/antibody-risk-assessment.git
cd antibody-risk-assessment
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[desktop]"
# Optional: add local ESM2 zero-shot LLR & de-risking support
# .\.venv\Scripts\python.exe -m pip install ".[desktop,dl]"
.\.venv\Scripts\python.exe -m desktop.main
```

Run tests (install `dev` extra for `pytest`):
```powershell
.\.venv\Scripts\python.exe -m pip install ".[desktop,dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest validation/tests -q
```

## Scientific Scope & License

All rule scores, biophysical descriptors, zero-shot LLR values, and frozen ML estimates are research-support indicators requiring experimental confirmation. Source code is released under the [MIT License](LICENSE); third-party binary packaging and licensing gates are tracked in [DELIVERY_STATUS.md](docs/product/DELIVERY_STATUS.md).
