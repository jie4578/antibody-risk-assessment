# BioResearch Workbench

**Local-first research decision support · 5.0.0rc1 local candidate**

[Local integration and rollback notes (Chinese)](docs/V5.0.md). Delivery records and screenshots below refer to the previous candidate.

[中文](README.md) · [Architecture](docs/product/SYSTEM_ARCHITECTURE.md) · [Synthetic walkthrough](docs/product/DEMO_WALKTHROUGH.md) · [Delivery status](docs/product/DELIVERY_STATUS.md)

The workbench brings sequence rules, protein kinetics, external experimental reports, literature evidence and human research notes into a traceable desktop workflow. For research assistance and human decisions, not clinical diagnosis or experimental validation.

![Actual Windows executable with synthetic inputs](docs/product/images/sequence.jpg)

## Eight pages

1. Single analysis: input checks, PTM/chemical liability rules and simplified positional CDR labels, primarily on VH; not automatic antibody numbering.
2. Batch analysis: CSV/XLSX/FASTA, explicit field mapping, CSV/XLSX export.
3. Mutation: specified substitutions and rule comparison; score changes are not experimental improvements.
4. Literature: explicitly initiated Europe PMC/PubMed network searches.
5. AI assistant: result summaries and optional Provider explanations; Mock is not an actual LLM or verified science.
6. Settings: configuration and optional ML deployment checks, without automatic training.
7. Protein engineering: SQLite v3, provenance, C.1 rates and implemented C.2A Michaelis–Menten conditional fitting, curves/residuals and reports.
8. Research workflow: read-only BioLab/literature outputs, manual associations, historical case restoration and Markdown/DOCX reports.

BioLab-Copilot 0.1.0 and Local Literature Evidence Assistant v0.4 preview retain independent environments. The desktop reads their existing outputs; it does not automatically execute their engines. MERGE-02A remains disabled. C.2B-1 intervals are an existing API, not integrated into the C.2A panel; C.2B-2A propagation is synthetic-only.

## Source quick start

CPython 3.12 is one of the validated source CI versions (3.10/3.11/3.12). Initial dependency installation requires network access. No dependencies were installed for this documentation delivery.

```powershell
git clone https://github.com/jie4578/antibody-risk-assessment.git
cd antibody-risk-assessment
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[desktop]"
.\.venv\Scripts\python.exe -m desktop.main
```

No global PowerShell policy change is needed. The desktop extra includes python-docx; Markdown remains available without it. Optional Providers require explicit configuration and may transmit data or incur costs. Local ML requires separate trusted artifacts and runtime validation; ordinary users need not train models. See the [ML checklist](docs/ML_DEPLOYMENT_CHECKLIST.md).

## Interpretation and delivery

A higher rule score means less rule penalty, not higher risk or a clinical probability. C.1 NOT_ESTABLISHED is preserved. Fitting does not validate a mechanism. The synthetic ELISA midpoint C≈10 ng/mL is not an unknown-sample concentration; curve_validated=false and validated_quantification_enabled=false remain visible. Citation location is not scientific truth. Hashes establish content consistency, not producer authentication. The three demo inputs have no shared molecule/sample identity; associations are user declarations. Reopened JSON is history, requiring explicit reattachment and reconfirmation.

Baseline `b7c144e9b60b17abc0d49e66ed8741464fb3bca7` passed six regular jobs in [CI 46144252223](https://github.com/jie4578/antibody-risk-assessment/actions/runs/46144252223). Actual local frozen calculations, two-process restoration and report export have acceptance evidence. The reviewed onedir is 252.199 MiB/1316 files; compiled unsigned Setup is 74.586 MiB. These are candidate-specific figures. Installer execution and clean Windows 10/11 qualification are NOT validated. MSVC, iconv, Qt and final licensing remain open. **Public binary distribution is not authorized.** No candidate download is provided.

Source is [MIT](LICENSE); third-party components retain their terms. [Portfolio/interview notes](docs/product/PROJECT_PORTFOLIO.md) explicitly describe AI-assisted engineering and remaining limitations.
