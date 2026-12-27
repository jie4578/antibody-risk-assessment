# 项目作品集与面试准备指南

本文档面向 **AIDD / 计算生物 / 生物信息研发** 与 **AI4Science / 科研软件工程** 两类岗位，提炼 BioResearch Workbench 的核心科学成果、简历写法与高频深度面试问答。所有指标均来自仓库内可复现脚本与冻结验证报告。

---

## 一、项目定位与解决的真实科研痛点

抗体早期可开发性评估与蛋白质工程实验分析普遍存在三个断层：
1. **纯 1D 基序工具假阳性高、缺少物理化学依据**（忽略抗体真实 CDR 编号、电荷/疏水性质与结构保守性）；
2. **学术 AI 预测脚本普遍缺乏反泄漏与跨家族外部验证**，在近亲序列上指标虚高，换骨架后失效；
3. **序列分析、突变设计、酶动力学拟合、文献证据与报告整理割裂**，数据易丢失溯源且 LLM 容易产生文献幻觉。

本项目以本地优先 PySide6 桌面工作台为载体，将 **抗体生信 v3 → ESM2 零样本突变去风险 → 严格反泄漏基准验证 → 酶动力学统计拟合 → 防幻觉文献/案例与多格式报告** 串联为完整闭环。

---

## 二、按目标岗位拆分简历文案（建议按岗位二选一，不要平均铺开）

### 版本 A：投递 AIDD / 计算生物 / 生物信息 / AI4Science 研发岗（重点突出科学验证与蛋白模型）

**中文简介（约 120 字）**：
> 主导开发面向抗体可开发性与蛋白质工程的本地科研工作台（Python / PyTorch / ESM2 / SciPy / PySide6）。构建纯 Python IMGT 锚点抗体切分与 Fv 理化计算引擎，在 Jain 2017（137 临床抗体）上将显著实验关联由旧基线的 0 项提升至 64 项（q<0.05），在 AIntibody（N=427）上单特征 HIC 相关达 ρ=0.646；基于 ESM2-150M 实现零样本 Masked Marginal 突变耐受度与去风险陷阱拦截，在真实突变体上亲和力零样本相关达 ρ=0.496；并建立一次性密封测试与 GDPa3 跨来源盲测审计，诚实定位近亲泄漏与泛化边界。

**核心成果 Bullet（可直接放简历）**：
* **抗体生信建模、3D 结构 rSASA/SAP 与临床实证**：基于免疫球蛋白保守锚点（`C23/W41/C104/W118-F118`）实现零 C 依赖 VH/Vκ/Vλ 识别与 IMGT 7 区切分（Jain 274/274 链 100%、AIntibody 1,372 链 99.4%–100%），集成 Pace (1995) MW/NanoDrop ε₂₈₀、Jain 137 离线临床红绿灯、CDR-H3 ≥80% 克隆家族聚类（检出 Jain 中 4 对真实临床姊妹抗体）及纯 Python+NumPy PDB/mmCIF Shrake–Rupley rSASA（埋藏假阳性降噪）与 5Å 空间 SAP；在 Jain 137 临床抗体 10/12 项实验上复现显著生物物理关联（PSR ρ=+0.386，HIC ρ=+0.357，HEK 表达 ρ=-0.313）。
* **蛋白语言模型零样本去风险与多点合成下单**：复用本地 `ESM2-150M` Masked LM head 实现单点/多点 LLR 与位点熵计算，结合化学风险重扫自动拦截“高进化分但引入新风险”的陷阱（如曲妥珠单抗 `N55D→DG` 异构化、`G56N→N-糖基化`），支持多点组合突变独立 Diff 核对与零差错合成 FASTA/Excel 导出；在 AIntibody Challenge 1 真实近亲突变体（N=53）上零样本预测 `-log10(KD)` 达 ρ=+0.496（p=1.6×10⁻⁴），并定量揭示亲和力与 HIC 疏水性（ρ=+0.328）权衡。
* **反泄漏 ML 基准与湿实验酶动力学统计**：设计预注册 + 一次性密封 TEST 集基准（下架 R²<0 的 Tm/Tagg/BVP 终点），通过序列相似性审计发现 AIntibody 内部 84/95 测试样本一致性 ≥0.90，并在零重叠外部集 GDPa3（N=79）上锁盲验证 HIC 相关性由 0.835 降至 0.232；酶学侧同时提供 96 孔板快速湿实验拟合（`<LOQ`/`OVRFLW` 截尾处理、米氏/底物抑制 $K_i$/Hill 模型、$k_{\text{cat}}$/$k_{\text{cat}}/K_m$、WT 倍数对比）与 Wilks 剖面似然非对称置信区间及弱可辨识诊断。

**English Résumé Summary (AIDD / CompBio)**:
> Built a local-first antibody developability and protein-engineering workbench (Python, PyTorch/ESM2, SciPy, PySide6). Engineered pure-Python IMGT-anchor VH/Vκ/Vλ segmentation (100% on 274 Jain clinical chains), paired Fv biophysics (MW/NanoDrop ε₂₈₀, Jain 137 clinical lights, CDR-H3 clonotyping), and pure-Python+NumPy PDB/mmCIF Shrake–Rupley rSASA & 5Å SAP, lifting FDR-significant clinical assay associations on Jain 2017 from 0/576 to 64/444 (PSR ρ=+0.386, HIC ρ=+0.357) and reaching single-feature HIC ρ=+0.646 on AIntibody (N=427). Implemented zero-shot ESM2-150M Masked Marginal LLR mutation scoring with automated chemical-trap filtering and verified combo synthesis order export (zero-shot affinity ρ=+0.496 on AIntibody Ch1 close mutants), alongside a leakage-audited external HIC holdout on GDPa3 (N=79, ρ=0.232) and express 96-well + profile-likelihood Michaelis–Menten / Substrate Inhibition / Hill enzyme kinetics.

---

### 版本 B：投递 AI 应用 / Agent / 生物医药软件工程岗（重点突出系统架构与可靠性）

**核心成果 Bullet**：
* **全栈桌面架构与异步状态控制**：基于 PySide6 设计 8 页模块化桌面工作台，通过线程安全 Worker、generation token 防竞态机制和优雅退出调度，避免长耗时 ESM2 推理、非线性拟合与外部 API 请求污染当前 UI 状态；建立千余项自动化测试与跨平台源码 CI。
* **防幻觉科研检索与隐私受控 Copilot**：集成 Europe PMC / PubMed 实时检索、7 天 SQLite 缓存与 Citation Validator 强制校验 PMID/DOI 拦截编造引用；采用“确定性证据快照 + LLM 解释层解耦”架构，默认剥离完整 VH/VL 序列及本地路径保护保密资产。
* **多源只读整合与可追溯多格式报告**：通过受限路径/SHA256 只读适配器对接独立实验分析与文献批次输出，支持隐私安全的 `.biocase.json` 案例存取及一键导出含生信切分与理化结果的 Word、Excel 证据台账、离线组会 HTML 幻灯片与 Markdown。

---

## 三、十大高频深度面试问答（5 题生物信息/AI + 5 题工程架构）

### 1. 为什么旧版规则在 Jain 2017 上零显著，升级 `antibody_bio v3` 后一下出现 64 项显著关联？
两点生物学原因：① 旧版把 CDR 硬编码在 `31–35 / 50–65 / 99–110`，套在轻链和不同长度 CDR-H3 上大面积错位；② 化学修饰基序（`NG/DG/M`）主要反映**长期储存化学降解**，而 Jain 2017 测的 PSR / AC-SINS / BVP / HIC / HEK 表达测的是**即时表面静电与疏水相互作用**。修正 IMGT 切分并补上理论 pI、pH 7.4/6.0 净电荷、FvCSP 和 CDR 芳香族计数后，经典生物物理规律（如正电荷过高导致静电非特异性黏附 PSR、CDR 芳香族富集拉长 HIC）自然浮现；同时热稳定性 `Fab Tm` 依然不显著，也符合“Tm 由 3D 核心堆积决定而非 1D 电荷”的物理常识。

### 2. 在原生 Windows 不依赖 ANARCI/HMMER 的情况下，怎么保证抗体切分准确？
免疫球蛋白可变区的 β-桶折叠由 4 个高度保守的锚点支撑：`FR1` 末 `C23`（+3 aa 后即 IMGT CDR1）、`FR2` 核 `W41`（前 2 aa 接 CDR1，后 14 aa 接 CDR2）、`FR3` 末 `C104`（紧接 CDR3）、`FR4` 首 `W118/F118`（`[WF]GxG` 基序）。通过打分匹配保守上下文（兼容鼠源/嵌合 FR2、J 区体细胞高频突变如 olaratumab `WDQGT`、以及 `YYCC` 双半胱氨酸防误选 `C104`），并用保守 `R75` / `G[VI]P..RFS` 微调 FR3 起点，实现了 274/274 Jain 临床链 100% 切分与链型分类，同时在缺少锚点时诚实标为 `UNSEGMENTED` 绝不退回硬编码下标。

### 3. ESM2 没看过抗原，为什么零样本 LLR 在 AIntibody Ch1 上与亲和力 `-log10(KD)` 达 ρ=+0.496？为什么不能只靠 LLR 选突变？
这与 *Nature Biotechnology* 2023（Hie et al.）报道的现象一致：通用蛋白语言模型学到了天然抗体骨架与 CDR 环的进化共变规律，高 LLR 替换倾向于稳定 CDR 预组织构象或修正非天然异常残基（例如司库奇尤单抗 CDR-L3 游离 `C97`），而极低 LLR 替换大概率破坏折叠或结合面。但只看 LLR 有两个致命盲区：① **不认识 CMC 化学陷阱**（如曲妥珠单抗 `N55D` 的 LLR 高达 +1.664，却把 `NG` 脱酰胺变成了 `DG` 异构化）；② **亲和力与可开发性存在权衡**（我们在 Ch1 近亲突变体中实测高 LLR 与 HIC 疏水性呈正相关 ρ=+0.328）。因此必须将 ESM2 LLR 与 `v3` 化学风险拦截、理化漂移（ΔCharge / ΔGRAVY）联合展示。

### 4. AIntibody 内部 HIC 达 ρ=0.835，外部 GDPa3 盲测为何跌到 0.232？为什么不拿 GDPa3 重训调参？
首先，相似性审计发现 AIntibody 内部测试集有 **84/95 样本与训练集配对最小序列一致性 ≥ 0.90**，高分本质上是**近亲家族内插**；其次，GDPa3（N=79，其中 71/79 一致性 < 0.70）不仅序列远源，而且存在跨实验室色谱柱/梯度协议差异。GDPa3 作为一次性锁盲外测集，一旦揭盲就进入已观察态——如果根据结果反过来调特征或重训，只会制造新一轮过拟合，破坏科学结论的可信度。正确做法是如实披露泛化边界，等待新来源多样化数据或引入 3D 结构表面特征（如 rSASA/SAP）从表征层面突破。

### 5. 酶动力学不确定性为什么用剖面似然（Profile Likelihood）而不是普通非线性回归的协方差标准误（Wald 区间）？
米氏方程是非线性模型，在常见小样本（6–10 个底物浓度）或底物浓度未充分覆盖 $K_m$ 两侧时，$K_m$ 与 $V_{\max}$ 高度正相关（相关性常 >0.98），似然曲面极度偏斜甚至单侧开放。普通协方差矩阵给出的对称 Wald 误差棒会严重低估不确定性，甚至给出负的下界；而剖面似然逐点固定目标参数并重新优化冗余参数，能给出非对称区间并自动检测“弱可辨识”或“单侧无界（`NOT_IDENTIFIABLE`）”，避免实验员被高 $R^2$ 假象误导。

### 6. 如何设计防幻觉的文献检索与受控 AI 解读？
采用三层隔离：① **真数据源**：调用 Europe PMC / PubMed 官方 API 并本地 SQLite 缓存，所有标题、作者、PMID/DOI 均来自真实返回；② **确定性摘要与解释解耦**：先由确定性代码汇总已有证据快照（不调用 LLM），再让 Copilot 仅基于该快照做解读，禁止模型调用工具篡改数字或编造机理；③ **输出校验与脱敏**：Citation Validator 强制核对回答中所有 PMID/DOI 均存在于当次证据集合，且发往远程 Provider 的上下文默认剥离完整 VH/VL 原始序列与本地绝对路径。

### 7. 为什么用只读结果合同对接 BioLab 与文献批次，而不是把三个项目的依赖硬合到一个 Python 环境？
不同科研工具的底层依赖版本存在冲突（如 BioLab 要求 NumPy <2.5，而主工作台支持更新环境；可选 DL 推理又依赖大体积 PyTorch）。通过版本化 JSON manifest + SHA256 只读适配器解耦，既能在统一界面里汇总结果与导出报告，又避免“依赖地狱”和任意命令执行风险；同时 `.venv` 基础环境缺 `torch` 时自动给出清晰降级指引，保证核心功能开箱可用。

### 8. 桌面端多线程异步任务（ESM2 / 拟合 / 文献）如何避免竞态和界面卡死？
所有耗时计算封装进后台 `Worker` 交给 `QThreadPool`，界面每次发起请求绑定单调递增的 `generation token` 与输入指纹快照；如果用户在推理期间修改了序列、切换案例或发起了新任务，旧任务返回后比对 token/快照不符即直接丢弃，绝不覆盖新结果或错误解锁按钮。关闭窗口时取消排队任务并等待活跃线程安全收敛。

### 9. 案例保存和 Word / Excel / 组会 HTML 导出如何平衡“科研可追溯”与“数据隐私”？
案例文件（`.biocase.json`）只保存规则结果、IMGT 切分长度、Fv 理化摘要、结构化风险条目和来源 SHA256，**不落盘完整原始 VH/VL 序列、不复制原始 PDF、不泄露本机绝对路径**（导出报告统一经过 `without_paths` 脱敏）；Excel 导出全部强制按字符串单元格写入，防止题名以 `=`/`+` 开头触发公式注入；组会 HTML 附带严格 CSP 策略且纯离线可打印。

### 10. 在 AI 辅助开发（如 Codex）中，你如何防止项目失控并保证自己真正掌握技术？
明确人机分工：AI 适合加速样板代码、单元测试和 UI 封装，但**科学问题定义、生物学合理性审查、公开数据实证与范围收敛必须由人主导**。例如开发后期曾发现编码 Agent 倾向于过度堆砌防御性审计与档案功能，偏离生物科研核心；我们主动叫停功能膨胀，把重心拉回到 IMGT 切分、Jain/AIntibody 实证对比和 ESM2 零样本突变评测，用真实公开实验数字检验每一项改动，并修掉了 PySide6 `QMenu` 悬空引用等真实缺陷。
