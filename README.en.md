# BioResearch Workbench

**Local-first research workbench for antibody developability and protein engineering** (`5.0.0rc2` local candidate)

Open a case with Ctrl+O and use Ctrl+L to compare a selected local file against its saved registration. Record review notes, save a separate copy with Ctrl+Shift+S, then export the report. The [handoff guide](docs/V5.0.md) is in Chinese.

Combines **antibody bioinformatics (`IMGT` conserved-anchor segmentation + paired Fv biophysics)**, **zero-shot `ESM2-150M` mutation tolerance & liability de-risking**, **leakage-audited ML benchmarks**, **enzyme kinetics fitting with profile-likelihood diagnostics**, and **traceable case & multi-format report exports** inside a single PySide6 desktop application. Built for research decision support, not clinical diagnosis or wet-lab replacement.

[中文](README.md) · [Portfolio & Interview Guide](docs/product/PROJECT_PORTFOLIO.md) · [Architecture](docs/product/SYSTEM_ARCHITECTURE.md) · [Delivery Status](docs/product/DELIVERY_STATUS.md)

![BioResearch Workbench Desktop](docs/product/images/sequence.jpg)

---

## Key Scientific & Engineering Highlights

1. **Antibody Bioinformatics v3 ([`antibody_bio/`](antibody_bio/)) — Real Clinical Biophysical Signal (Zero ML Training)**
   * **Pure-Python IMGT-anchor chain typing & 7-region segmentation** (`C23 / W41 / C104 / W118-F118`, no HMMER/C-compiler setup on Windows): **100% (274/274)** segmentation and **100% VH / Vκ / Vλ** typing across all 137 clinical mAbs in Jain 2017; **99.4% VH / 100% VL** across 1,372 unique chains in AIntibody 2026 (99.7%–100% exact residue match).
   * **Deterministic Fv biophysics & expanded liabilities**: theoretical pI, net charge (pH 7.4/6.0), Sharma FvCSP, CDR aromatic density, GRAVY, CDR-H3 length; unpaired free Cys and non-canonical Trp oxidation (automatically excluding structural `C23/C104/W41/W118`), `DP` cleavage, and overlapping N-glycosylation.
   * **Empirical lift over fixed-index `frozen_v1`** ([`examples/benchmark_v1_vs_v3.py`](examples/benchmark_v1_vs_v3.py)): on **Jain 2017** (137 clinical mAbs × 12 assays), FDR-significant associations (`q < 0.05`) jump from **0 / 576** (`frozen_v1`) to **64 / 444** across **10 / 12** assays (PSR vs `fv_net_charge_ph60` ρ=+0.386; HIC vs `cdr_aromatic_count` ρ=+0.357; HEK titer vs `vl_cdr_net_charge` ρ=-0.313). On **AIntibody** (N=427), the single zero-training feature `cdr_aromatic_count` reaches **Spearman ρ = +0.6456 (p = 1.0×10⁻⁵¹)** with HIC.

2. **Zero-Shot ESM2 Mutation Tolerance & De-Risking Scanner ([`antibody_bio/mutation_scoring.py`](antibody_bio/mutation_scoring.py))**
   * Computes **Masked Marginal Log-Likelihood Ratios (LLR)** and site Shannon entropy using local `facebook/esm2_t30_150M_UR50D` (no fine-tuning).
   * Scans all 19 single-point substitutions across a liability motif while automatically catching newly introduced chemical traps (e.g., on Trastuzumab `NG@55-56`, surfaces clean `N55S (+2.713)` / `N55T (+1.652)` and catches high-LLR `N55D (+1.664)` because it creates `DG` isomerization; on Secukinumab CDR-L3 free `C97`, recommends canonical `C97L/I/V/F/P`).
   * **Real mutant validation (AIntibody Challenge 1, [`examples/demo_esm2_mutation_scoring.py`](examples/demo_esm2_mutation_scoring.py))**: on close variants (1–5 substitutions, N=53), zero-shot `total_LLR` correlates with experimental antigen affinity `-log10(KD)` at **Spearman ρ = +0.496 (p = 1.6×10⁻⁴)** while revealing a realistic affinity–hydrophobicity tradeoff (HIC ρ=+0.328).

3. **Leakage-Audited ML Benchmark & External Holdout ([`validation/`](validation/README.md))**
   * One-time sealed TEST evaluation on AIntibody: `ESM2 + Ridge` achieves internal HIC Spearman ρ = `0.834662`, R² = `0.625834` (N=72); poorly calibrated endpoints (`Tm / Tagg / BVP`, R² < 0) are intentionally excluded from runtime.
   * Residual similarity audit showed `84/95` TEST pairs had ≥0.90 paired-min sequence identity to TRAIN. In the independent cross-source **GDPa3** blind test (**N=79**), HIC rank association dropped to **Spearman ρ = `0.231901` (95% bootstrap CI `[0.005418, 0.437591]`)** — explicitly documenting that `family-independent` generalization is not established.

4. **Enzyme Kinetics & Desktop Research Workflow ([`protein_engineering/`](protein_engineering/), [`desktop/`](desktop/))**
   * SQLite v3 provenance, explicit-window C.1 initial rates, analytical-Jacobian C.2A Michaelis–Menten fitting (rejecting extreme-coverage fits even at R²=1), and C.2B profile-likelihood identifiability API.
   * 8-page PySide6 workbench with Europe PMC/PubMed citation validation, read-only BioLab/literature adapters, privacy-preserving `.biocase.json` persistence (no raw sequences saved), and Word / Excel / offline HTML slide / Markdown exports carrying `antibody_bio v3` results.

---

## Quick Start

```powershell
git clone https://github.com/jie4578/antibody-risk-assessment.git
cd antibody-risk-assessment
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[desktop]"
# Optional: add local ESM2 zero-shot LLR & de-risking support
# .\.venv\Scripts\python.exe -m pip install ".[desktop,dl]"
.\.venv\Scripts\python.exe -m desktop.main
```

Run tests:
```powershell
python -m pytest -q
python -m pytest validation/tests -q
```

## Scientific Scope & License

All rule scores, biophysical descriptors, zero-shot LLR values, and frozen ML estimates are research-support indicators requiring experimental confirmation. Source code is released under the [MIT License](LICENSE); third-party binary packaging and licensing gates are tracked in [DELIVERY_STATUS.md](docs/product/DELIVERY_STATUS.md).
