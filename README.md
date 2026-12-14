# BioResearch Workbench

**生物科研决策支持工作台 · 5.0.0rc1 本地候选版**

[启动、版本整合与回退说明](docs/V5.0.md) · 下方交付记录和演示截图沿用 4.1。

面向抗体与蛋白质工程研究的本地优先桌面工作台，整合序列规则、动力学计算、独立实验报告、文献证据、人工案例记录和综合报告。用于科研辅助和人工决策，不用于临床诊断，不替代实验验证。

[English](README.en.md) · [中文手册](docs/product/USER_GUIDE_ZH_CN.md) · [合成演练](docs/product/DEMO_WALKTHROUGH.md) · [交付状态](docs/product/DELIVERY_STATUS.md) · [作品集](docs/product/PROJECT_PORTFOLIO.md)

![真实 Windows EXE：合成序列分析](docs/product/images/sequence.jpg)

*截图来自实际候选 EXE 的正常 Windows 窗口。使用合成数据，路径区域按[素材说明](docs/product/images/PROVENANCE.md)处理。没有生成虚假 UI。*

## 八个页面

| 页面（导航顺序） | 已实现能力 | 使用边界 |
| --- | --- | --- |
| 单条分析 | 序列检查、PTM/化学稳定性规则位点、规则评分、简化 CDR 区域 | 主要规则输入为 VH；固定位置标记不是自动 IMGT/Kabat 编号 |
| 批量分析 | CSV/XLSX/FASTA、字段映射、批量规则分析、CSV/XLSX 导出 | 必须核对 ID 与链映射 |
| 突变 | 指定替换、比较规则命中与计算分数 | 分数变化不证明实测稳定性或亲和力改善 |
| 文献 | 用户明确发起的 Europe PMC/PubMed 检索 | 联网，检索词会发送至服务；不同于第八页离线阅读 |
| AI 助手 | 结果摘要及可选 Provider 解释 | 真实 Provider 需显式配置；Mock 不是实际 LLM，解释不是已验证事实 |
| 设置 | Provider 配置、可选 ML 部署检查 | 不默认训练、下载模型或调用服务 |
| 蛋白质工程 | SQLite v3、来源审计、C.1 初始速率、**C.2A Michaelis–Menten 条件拟合**、曲线/残差及本地报告 | NOT_ESTABLISHED 保留；拟合不验证机制 |
| 科研工作流 | BioLab 只读结果、文献严格阅读、人工关联、本地案例保存/恢复、Markdown/DOCX | 历史需显式重接来源及重新确认关联；不自动执行外部引擎 |

![真实 C.2A 拟合和残差](docs/product/images/kinetics.jpg)

*独立的合成酶数据：Km=20 µM，Vmax=5 µM/min。不是抗体或 ELISA 样品；桌面未计算参数区间。*

## 三项目整合关系

- **Antibody Risk Assessment（本仓库）**：主桌面、序列规则、蛋白质工程计算、案例与报告。
- **[BioLab-Copilot](https://github.com/jie4578/BioLab-Copilot)**：在独立环境计算，主程序只读接入已有 manifest 和报告。参考 0.1.0，提交 `dcc7ac4a9accae4a03ad7857950169e0f2ed640c`。
- **[Local Literature Evidence Assistant](https://github.com/jie4578/local-literature-evidence-assistant)**：独立生成文献结果，工作台读取 schema v2 批次、文档与引文物理页码。参考 v0.4 预览，提交 `99ac4a54de687239b68b57ace19b24ecb32c6269`。

两个外部引擎没有整体嵌入 Windows EXE。BioLab 的 Python 3.11–3.13、NumPy <2.5 合同与当前 Windows 构建环境不同，不强行统一依赖。**MERGE-02A 自动执行保持冻结**。[架构与可信边界](docs/product/SYSTEM_ARCHITECTURE.md)

![实际 BioLab 只读指标](docs/product/images/biolab.jpg)

## 快速开始

### 开发者源码安装与启动

示例使用已验收源码 CI 中的 CPython 3.12。首次安装会下载依赖；本轮没有执行依赖安装。

```powershell
git clone https://github.com/jie4578/antibody-risk-assessment.git
cd antibody-risk-assessment
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[desktop]"
.\.venv\Scripts\python.exe -m desktop.main
```

无需全局修改 PowerShell 执行策略。桌面入口另声明为 `antibody-workbench`。项目要求 Python >=3.10，源码 CI 矩阵为 3.10/3.11/3.12；其他运行和打包环境需分别核验。desktop 依赖包含 python-docx；缺少它时 DOCX 明确报错，Markdown 仍可用。

### 合成案例

使用[公开合成材料](docs/product/demo/README.md)按[标准演练](docs/product/DEMO_WALKTHROUGH.md)操作：序列分析 → BioLab 报告 → 文献证据 → 人工关联 → 保存 → 重启重接来源 → 报告。无需 API Key、外部引擎执行或模型训练。

### 可选 Provider 与 ML

真实 Provider 在“设置”中显式配置后才请求，核对发送内容、服务条款及费用；不把密钥写入代码、案例或截图。离线 Mock 仅供演示。见[AI 功能边界](docs/AI_RESEARCH_COPILOT.md)。

本地 ML 是独立可选部署，需要可信产物、相容依赖及实际推理验收；不是基础冻结程序的默认能力。静态 READY 不证明推理或科学有效性。普通用户无需运行训练脚本。见[ML 部署清单](docs/ML_DEPLOYMENT_CHECKLIST.md)。

## 验收状态（2026-11-28）

| 层级 | 实际状态 |
| --- | --- |
| main 源码 CI | 基线 `b7c144e9b60b17abc0d49e66ed8741464fb3bca7`；[Run 46144252223](https://github.com/jie4578/antibody-risk-assessment/actions/runs/46144252223) 六项常规作业成功，Training/Live opt-in 跳过 |
| 本机冻结 onedir | 八页、SciPy C.1/C.2A/chi2、双进程案例恢复、Markdown/DOCX 有实际验收；本轮补拍正常 GUI |
| 候选规格 | 252.199 MiB、1316 文件，仅适用于已验收候选 |
| Setup 编译 | 74.586 MiB，成功、未签名，未完成安装卸载验收 |
| 干净 Windows 10/11 | 未验收 |
| 公开二进制分发 | **不允许**：最终许可及客户端验收未完成；不提供候选下载 |

[完整交付状态及发行阻断](docs/product/DELIVERY_STATUS.md)。源码 CI、本机候选、Setup 编译和公开发行分别管理。

## 科研解释与未实现能力

**规则分数越高表示规则罚分越少，不是风险越高。** 分数不是临床风险概率或实测可开发性。简化固定位置 CDR 标记不是专业编号。

C.2A 已接入桌面。C.2B-1 条件区间是现有计算 API，尚无该桌面 UI；C.2B-2A 仅合成传播，不代表真实实验误差。WT 比较、kcat、结构验证和完整 DBTL 不因规划标签而成为已完成功能。

合成 ELISA 保留 `curve_validated=false`、`validated_quantification_enabled=false`；C≈10 ng/mL 是曲线中点，不是未知样品浓度、亲和力或临床有效性证明。文献 verified 仅是上游定位声明；引文组不代表独立实验或证据强度。SHA256 检查内容一致性，不认证生产者或实验真实性。

AB-RD-DEMO-001 的三个来源没有共同分子或样品身份。关联属于用户声明；案例 JSON 可编辑，不是不可篡改审计证明。

### 历史封存证据

以下数字来自既有报告，**不是本轮重新训练或评价结果，更不是产品临床精度**：GDPa3 外部 HIC N=79，Spearman ρ=0.231901，95% CI [0.005418, 0.437591]。跨来源和协议，不能直接与内部结果横比。既有 TEST 84/95 配对样本与训练的最低链身份相似度≥0.90，不能称为 family-independent；已打开 TEST 不能重新当作未触碰验证集。见[历史研究说明](docs/PROJECT_INTERVIEW_GUIDE.md)和[候选版本说明](docs/RELEASE_NOTES_V4_1.md)。本轮不重新访问封存评价数据。

## 文档与许可

[手册](docs/product/USER_GUIDE_ZH_CN.md) · [架构](docs/product/SYSTEM_ARCHITECTURE.md) · [案例](docs/product/DEMO_WALKTHROUGH.md) · [作品集及十问](docs/product/PROJECT_PORTFOLIO.md)

旧文档保留原日期和结论；当前八页以产品文档为准。项目源码 [MIT](LICENSE) 不覆盖所有打包组件。MSVC 资格、iconv 对应源码及重链接材料、Qt/PySide 源码提供、最终许可闭包仍阻断公开二进制发行。
