# BioResearch Workbench

[![CI](https://github.com/jie4578/antibody-risk-assessment/actions/workflows/ci.yml/badge.svg)](https://github.com/jie4578/antibody-risk-assessment/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/jie4578/antibody-risk-assessment?color=087772)](https://github.com/jie4578/antibody-risk-assessment/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**面向抗体可开发性与蛋白质工程的本地优先科研工作台**（`v5.0.0`）

将**抗体序列生信（IMGT 锚点切分、MW/NanoDrop ε₂₈₀、Jain 137 临床红绿灯与 3D 结构 rSASA/SAP）**、**批量克隆聚类与湿实验 2D Lead 筛选**、**ESM2 零样本突变去风险与多点组合合成下单**、**跨数据集防泄漏科学验证**、**快速 96 孔板与严格审计酶动力学拟合**以及**文献证据、案例留存与多格式报告**整合进同一个 PySide6 桌面工作台。定位为科研决策辅助工具，不替代湿实验验证，不用于临床诊断。

[English](README.en.md) · [作品集与面试深挖](docs/product/PROJECT_PORTFOLIO.md) · [中文手册](docs/product/USER_GUIDE_ZH_CN.md) · [V5.0 使用说明](docs/V5.0.md) · [系统架构](docs/product/SYSTEM_ARCHITECTURE.md)

![BioResearch Workbench 5步全流程实测演示](docs/product/images/demo_showcase.gif)

<details>
<summary>点击展开 4 张高清核心界面实测截图（单条临床红绿灯 / Jain 137 2D Lead 散点图 / ESM2 去风险与合成下单 / 快速酶动力学）</summary>

| 单条抗体 v3：IMGT 切分 · MW/NanoDrop ε₂₈₀ · Jain 137 临床红绿灯 | 批量克隆聚类 & 湿实验 2D Lead 散点图（Jain 137 实测 PSR） |
| :---: | :---: |
| ![单条分析 v3](docs/product/images/v3_clinical_lights.jpg) | ![批量 2D Lead 散点图](docs/product/images/batch_lead_scatter.jpg) |

| ESM2-150M 零样本去风险扫描（拦截 N55D→DG）+ 多点合成下单 | 快速湿实验酶动力学（96 孔板 / OVRFLW 剔除 / 95% 剖面 CI / WT 对比） |
| :---: | :---: |
| ![ESM2 去风险扫描与组合下单](docs/product/images/esm2_derisking.jpg) | ![快速湿实验酶动力学](docs/product/images/express_kinetics.jpg) |

</details>

---

## 核心科研与工程亮点

### 1. 抗体生信引擎 v3（[`antibody_bio/`](antibody_bio/)）—— 从 1D 字符串扫描到真实临床生物物理信号
* **零外部 C 依赖的 IMGT 保守锚点切分**（[`numbering.py`](antibody_bio/numbering.py)）：利用免疫球蛋白可变区保守锚点（`C23 / W41 / C104 / W118-F118`）自动识别 `VH / Vκ / Vλ` 并切分 7 区（`FR1–CDR1–FR2–CDR2–FR3–CDR3–FR4`），适配任意长度 CDR-H3 及鼠源/嵌合/J 区突变抗体（如 olaratumab `WDQGT`、seribantumab `YYCC`）。
  * **切分实测**：Jain 2017 全部 137 个临床抗体（274 条链）**切分率 100%（274/274）且 VH / Vκ / Vλ 分类 100%**；AIntibody 2026（686 组唯一配对 = 1,372 条链）切分率 **99.4%（VH）/ 100%（VL）**，与官方标注逐残基一致率 99.7%–100%。
* **确定性 Fv 理化面板、湿实验定量参数与离线临床红绿灯**（[`biophysics.py`](antibody_bio/biophysics.py)、[`liabilities.py`](antibody_bio/liabilities.py)、[`clinical_ref.py`](antibody_bio/clinical_ref.py)）：自动输出日常蛋白纯化所需的精确**分子量（MW，Da/kDa）**、**NanoDrop 摩尔消光系数（ε₂₈₀）**与 **`A280 (0.1% = 1 mg/mL)`**（Pace et al. 1995），以及理论 pI、pH 7.4/6.0 净电荷、FvCSP、CDR 芳香族占比、GRAVY 与 CDR-H3 长度；基于 **Jain 2017 全部 137 个临床抗体**离线经验分位数自动标注 TAP 风格 **🟢/🟡/🔴 临床参考红绿灯**与硬性 CMC 红灯（排除锚点 `C23/C104/W41/W118` 后的游离半胱氨酸、CDR N-糖基化、非保守色氨酸氧化、`DP` 酸水解等）。
* **纯 Python+NumPy 3D 结构 rSASA 去假阳性与空间 SAP**（[`structure_3d.py`](antibody_bio/structure_3d.py)）：直接导入 AlphaFold3 / IgFold / ABodyBuilder2 / RCSB 的 **PDB 或 mmCIF** 文件，零 C 依赖自动识别 VH/VL 链，用向量化 Shrake–Rupley 球面采样计算原子/残基 **rSASA（Tien 2013）**——自动将内核埋藏（`rSASA < 10%`）的 1D 风险降级以过滤假阳性，并计算 **5Å 空间疏水聚集倾向（SAP）**与 **10Å CDR 表面电荷斑块**。
* **批量克隆聚类、湿实验表征合并与交互式 2D Lead 筛选**（[`clonotype.py`](antibody_bio/clonotype.py)、[`lead_scatter.py`](desktop/widgets/lead_scatter.py)）：按 CDR-H3 长度与 **≥80% 一致性**自动归并克隆家族与标记 100% 重复克隆（在 Jain 137 上零配置检出 4 对真实临床姊妹抗体：`bevacizumab/ranibizumab`、`muromonab/teplizumab`、`rituximab/veltuzumab`、`siltuximab/sirukumab`）；支持模糊克隆 ID 合并外部湿实验数据表（Titer/SEC/Tm/HIC/ELISA/KD），在原生 2D 散点图上按临床红绿灯着色交互选 Lead，并导出筛选 Excel 与一键双链送单条分析。
* **公开临床数据实证对比（零 ML 训练，见 [`examples/benchmark_v1_vs_v3.py`](examples/benchmark_v1_vs_v3.py)）**：

| 数据集与实测终点 | 旧版固定下标基线 (`frozen_v1`) | 新版 `antibody_bio v3`（纯生物物理特征） |
| :--- | :--- | :--- |
| **Jain 2017**（137 临床抗体 × 12 项实验） | **0 / 576** 达到 FDR q < 0.05 | **64 / 444** 达到 FDR q < 0.05，覆盖 **10 / 12** 项实验（PSR vs `fv_net_charge_ph60` ρ=+0.386, q=9.0×10⁻⁴；HIC vs `cdr_aromatic_count` ρ=+0.357；HEK 表达 vs `vl_cdr_net_charge` ρ=-0.313） |
| **AIntibody 2026**（N=427，HIC 疏水性） | 最强单特征 `VH_oxidation` ρ=+0.500 | 单特征 `cdr_aromatic_count` 达 **ρ = +0.6456（p = 1.0×10⁻⁵¹）**；新增 `v3_cdr_trp_ox` 单特征 ρ=+0.471 |

### 2. ESM2 零样本突变耐受度与去风险饱和扫描（[`antibody_bio/mutation_scoring.py`](antibody_bio/mutation_scoring.py)）
* 基于本地 `facebook/esm2_t30_150M_UR50D` 的 **Masked Marginal 对数似然比（LLR）**（无需微调或标注训练），对单个突变评估进化/折叠耐受度与位点香农熵，并对高危位点一键扫描全部 19 种替代方案。
* **“进化模型 + 化学规则”双层拦截高分陷阱**（见 [`examples/demo_esm2_mutation_scoring.py`](examples/demo_esm2_mutation_scoring.py)）：
  * 曲妥珠单抗 CDR-H2 `NG@55-56` 扫描中，自动推荐干净且高耐受替代（`N55S +2.713`、`N55T +1.652`、`N55Q -0.425`），同时**自动拦截纯 ESM2 高分但引入新化学风险的陷阱**：如 `N55D`（LLR=+1.664，但引入 `DG` 高危异构化）、`G56S`（引入 `NS` 脱酰胺）、`G56N`（引入 `NYT` 糖基化）。
  * 司库奇尤单抗 CDR-L3 游离 `C97` 扫描中，ESM2 直接识别其为进化异常残基，推荐回归经典结构残基 `C97L (+5.244) / I / V / F / P`。
* **多点组合突变设计、独立 Diff 核对与零差错合成下单导出**（[`combo_mutation.py`](antibody_bio/combo_mutation.py)）：支持单条输入多点组合突变（如 `N55S, D102E` 或 `N55S+M83L`），自动执行 WT→Mut 独立逐残基 Diff 反向校验、组合后理化/临床红绿灯对比，并一键导出带校验标签的基因合成 **FASTA** 与 **Excel 下单表**。
* **真实突变体零样本评测（AIntibody Challenge 1，相对 Parental）**：在 1–5 点近亲突变体（N=53）上，零样本 `total_LLR` 与实测抗原亲和力 `-log10(KD)` 达 **Spearman ρ = +0.496（p = 1.6×10⁻⁴）**；同时如实观察到高 LLR 伴随 HIC 疏水性轻微上升（ρ=+0.328），印证了结合理化/化学风险联合过滤的必要性。

### 3. 反数据泄漏的 ML 基准与跨来源外部盲测（[`validation/`](validation/README.md)）
* 严格预注册、一次性开启密封 TEST 集（[`PHASE5_ML_BENCHMARK_SUMMARY.md`](validation/PHASE5_ML_BENCHMARK_SUMMARY.md)）：AIntibody 内部冻结 `ESM2 + Ridge` 在 HIC 达到 Spearman ρ = **0.834662**（R² = 0.625834, N=72），复合可开发性分类 ROC-AUC = 0.691；主动下架 R² < 0 的 Tm / Tagg / BVP 终点。
* **诚实暴露近亲泄漏与外部泛化衰减**：相似性审计揭示 AIntibody 测试集中 **84/95 样本与训练集最小序列一致性 ≥ 0.90**；随后在零精确重叠的独立跨来源数据集 **GDPa3（N=79）** 上一次性锁盲实测（[`PHASE8C_HIC_EXTERNAL_VALIDATION_RESULT.md`](validation/external_developability/PHASE8C_HIC_EXTERNAL_VALIDATION_RESULT.md)），HIC 排序相关性降为 **Spearman ρ = 0.231901（95% bootstrap CI `[0.005418, 0.437591]`）**。该结果明确界定冻结模型**不具备 `family-independent` 泛化能力**，已标记为观察态且不用于反向调参。

### 4. 酶动力学统计底座 + 现代化科研桌面工作台（[`protein_engineering/`](protein_engineering/)、[`desktop/`](desktop/)）
* **双轨酶动力学分析**：
  * **快速湿实验动力学面板**（[`express_kinetics.py`](protein_engineering/express_kinetics.py)、[`protein_express_kinetics.py`](desktop/widgets/protein_express_kinetics.py)）：面向日常酶标仪实验，支持 TSV/CSV 粘贴或 **96 孔板读数+布局矩阵直接导入**，自动识别并剔除 `<LOQ` / `OVRFLW` 截尾值；支持米氏方程（含 **Wilks $\chi^2(1)$ 95% 剖面似然非对称置信区间**）、**底物抑制（$K_i$）**与 **Hill 协同模型（$n_H$）**；自动换算精准 $k_{\text{cat}}\ (\text{s}^{-1})$ 与 $k_{\text{cat}}/K_m\ (\text{M}^{-1}\text{s}^{-1})$、Mutant vs WT 倍数对比、原生双图（拟合曲线 + 催化效率柱状图）及 Excel 导出。
  * **严格审计建档管线**：SQLite v3 溯源建档、C.1 显式窗口初始速率与 QC、C.2A 解析 Jacobian 米氏拟合（极端底物覆盖下即使 $R^2=1$ 亦拒绝伪参数，见 [C.2A 文档](docs/protein_engineering/PHASE_C2A_MM_IMPLEMENTATION.md)）以及 C.2B 剖面似然可辨识性 API（[`mm_uncertainty.py`](protein_engineering/mm_uncertainty.py)）。
* **全链路桌面工程**：PySide6 8 页工作台 + 快捷键导航、Europe PMC/PubMed 真实检索与防幻觉引用校验、只读对接 BioLab 与本地文献批次、隐私安全的 `.biocase.json` 案例留存（不落盘原始完整序列），支持导出 **Word、Excel 证据台账、离线组会 HTML 幻灯片、Markdown**（均已打通 `antibody_bio v3` 切分与理化结果）。

![快速湿实验酶动力学拟合与 WT 催化效率对比](docs/product/images/express_kinetics.jpg)

---

## 系统架构与八个页面

```mermaid
flowchart LR
    Seq["VH / VL 序列"] --> V3["antibody_bio v3<br/>IMGT切分 · Fv理化 · 扩展风险"]
    Seq --> Rules["历史基线规则<br/>frozen_v1 / overlap_v2"]
    Seq --> LLR["ESM2-150M 零样本 LLR<br/>单点耐受度 · 去风险扫描"]
    Seq --> FrozenML["冻结 ESM2 ML（可选）<br/>HIC / 复合概率"]
    V3 --> Case["桌面科研案例 (.biocase.json)<br/>无原始序列落盘"]
    Lit["Europe PMC / PubMed<br/>防幻觉引用校验"] --> Case
    Ext["BioLab / 文献批次<br/>只读适配器"] --> Case
    Case --> Reports["多格式报告导出<br/>Word · Excel · 组会HTML · MD"]
    Enzyme["时间序列数据"] --> PE["蛋白质工程 (SQLite v3)<br/>C.1初始速率 · C.2A米氏拟合 · C.2B剖面似然"]
```

| 页面 | 核心能力 | 说明与边界 |
| :--- | :--- | :--- |
| **1. 单条分析** | 5 标签页聚合：基线规则、**抗体生信 v3（IMGT 双链切分 + MW/NanoDrop ε₂₈₀ + Jain 137 临床红绿灯 + 3D PDB/mmCIF rSASA & SAP）**、可选 ML、科研摘要、受控 AI 解读 | 历史基线表保留固定下标以兼容旧基准；v3 自动执行 IMGT 切分与理化计算，可按需加载 PDB/mmCIF 做 3D 表面暴露降噪 |
| **2. 批量分析** | 基线扫描、**v3 克隆家族聚类（CDR-H3 ≥80%）与临床红绿灯筛选**、**湿实验表征数据模糊合并 + 2D Lead 交互散点图**、筛选 Excel 导出与双链送单条 | 适用于多克隆初筛与合并实测 Titer/SEC/Tm/HIC/KD 做 Lead 排序 |
| **3. 突变** | 规则突变模拟、**ESM2 零样本 LLR 与 19 种替代去风险扫描**、**多点组合突变独立 Diff 核对与合成下单 FASTA/Excel 导出**、可选配对 ML 比较 | LLR 反映进化/折叠耐受度，不含抗原结构，需结合湿实验验证亲和力 |
| **4. 文献** | Europe PMC / PubMed 在线检索、相关性标注与引用校验 | 联网检索，带本地 SQLite 缓存 |
| **5. AI 助手** | 基于确定性摘要的可控解释（支持 DeepSeek / OpenAI / Ollama / Mock） | 默认不发送完整 VH/VL 原始序列；不替代人工决策 |
| **6. 设置** | Provider 配置、本地密钥管理、可选冻结 ML 部署检查 | 不默认下载权重或触发训练 |
| **7. 蛋白质工程** | SQLite v3 建档、C.1 初始速率、C.2A 严格审计米氏拟合、**快速湿实验动力学（96 孔板导入 / $K_i$ / Hill / $k_{\text{cat}}$ / 剖面似然 CI / WT 对比）** | 快速湿实验面板免建库即贴即算；严格审计管线保留完整 SQLite 溯源 |
| **8. 科研工作流** | 案例概览、项目资料库与原件核对（[V5.0 说明](docs/V5.0.md)）、项目问答、BioLab/文献只读接入、Word/Excel/HTML/MD 导出 | 跨项目采用只读结果合同；支持 Ctrl+O 打开案例、Ctrl+L 核对原件与交接验证 |

---

## 快速开始

### 0. 零命令行一键上手（推荐给无编程背景的生物科研人员 · Windows）
1. **安装 Python（仅首次）**：前往 [python.org/downloads](https://www.python.org/downloads/) 下载安装 Windows 版 Python（推荐 3.12），安装界面底部**务必勾选 `Add python.exe to PATH`**。
2. **下载源码包**：点击本页面右上角绿色 **`<> Code` → `Download ZIP`**，解压到桌面任意文件夹。
3. **双击启动**：打开解压后的文件夹，直接双击 **[`一键安装并启动.bat`](一键安装并启动.bat)**——脚本会自动创建隔离环境 `.venv`、自动安装依赖（国内网络受限时自动切换清华镜像源）并弹出工作台窗口；之后每次使用双击即秒开，全程无需敲命令。

### 1. 开发者命令行安装（规则 + `antibody_bio v3` + 酶动力学 + 报告导出）
```powershell
git clone https://github.com/jie4578/antibody-risk-assessment.git
cd antibody-risk-assessment
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[desktop]"
.\.venv\Scripts\python.exe -m desktop.main
```

### 2. 启用本地 ESM2 零样本突变打分与去风险扫描（需 PyTorch / Transformers）
```powershell
.\.venv\Scripts\python.exe -m pip install ".[desktop,dl]"
.\.venv\Scripts\python.exe -m desktop.main
```
> 首次运行 `ESM2-150M` 需联网缓存权重，缓存后全程离线本地运行（CPU 亦可在 1–2 秒内完成单位点饱和扫描）。缺少 `torch/transformers` 时界面会给出清晰降级提示，不影响其他所有功能。

### 3. 一键复现核心科学验证脚本（需本地已准备公开数据 / ESM2 缓存）
```powershell
# 复现 Jain 2017 (N=137) & AIntibody (N=476) 上 v1 vs v3 生物物理对比与 IMGT 切分准确率
python examples/benchmark_v1_vs_v3.py

# 复现曲妥珠单抗 / 司库奇尤单抗去风险陷阱拦截与 AIntibody Ch1 零样本亲和力评测
python examples/demo_esm2_mutation_scoring.py
```

### 4. 运行自动化测试（需安装 `dev` 测试依赖）
```powershell
.\.venv\Scripts\python.exe -m pip install ".[desktop,dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest validation/tests -q
```

---

## 科学边界与说明

* **计算辅助边界**：规则分（分数越高表示规则罚分越低）、理化描述符、ESM2 零样本 LLR 与冻结 ML 均属于科研辅助估算，不代表临床成功率、实测可开发性或抗原结合亲和力（ΔΔG）。
* **历史基准隔离**：新增的 `antibody_bio v3` 与 `ESM2` 零样本模块独立于历史 `frozen_v1`、`Phase 5` 与 `Phase 8C` 封存验证，不改写既有实验结论。
* **发布与许可**：源码采用 [MIT License](LICENSE)。本地 Windows 候选构建及第三方原生依赖许可审核状态见 [交付状态](docs/product/DELIVERY_STATUS.md)；当前以源码形式交付，未提供公开发行安装包。
