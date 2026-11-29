# 系统架构与可信边界

4.1.0rc2；核对基线 b7c144e；2026-11-28。图表示实际数据流，不表示三个工具共用运行环境。

![系统架构](images/system-architecture.svg)

```mermaid
flowchart TD
  U[研究人员明确操作] --> UI[PySide6 八页工作台]
  UI --> K[序列规则 / 批量 / 突变 / C.1 C.2A]
  K <--> DB[SQLite v3 原件和 C.1 派生记录]
  K --> S[必要计算摘要]
  B[独立 BioLab：用户在外部运行] --> BR[已有报告 manifest]
  L[独立文献助手：用户在外部运行] --> LR[已有 v2 批次和文档结果]
  BR --> A[受限只读适配器：路径/句柄/结构/哈希/身份]
  LR --> A
  A --> W[科研工作流：当前快照 / 人工关联]
  S --> W
  W --> C[用户选择的案例 JSON：可编辑历史]
  C --> H[仅恢复历史：显式重接来源和重新确认]
  H --> W
  W --> R[本地 Markdown / DOCX，显式选择引文]
  UI -.显式配置与请求.-> P[可选 Provider：可能联网]
  UI -.独立部署.-> ML[可选 ML：可信产物和环境]
  R --> D[人工研究判断与后续实验]
```

| 层 | 实现位置 | 边界 |
| --- | --- | --- |
| UI | `desktop/main_window.py`、`desktop/widgets/` | 八页，后台结果绑定当前输入与会话 |
| 计算 | `core.py`、`scoring.py`、`protein_engineering/` | UI 复用既有 API，不重写拟合公式 |
| 来源读取 | `desktop/integrations/common.py`、`adapters.py` | 用户授权结果目录，不自动读取原始 PDF/实验输入或执行 manifest 命令 |
| 案例 | `case_context.py`、`case_record.py` | 历史与当前隔离，关联是用户声明，不增加 SQLite schema |
| 输出 | `case_report.py` 和各模块独立导出 | 缺失、历史、当前、用户判断分别标注 |

BioLab 原始导入、QC、计划确认、4PL 和报告在独立工具完成；主程序只读接入结果。文献 PDF 解析、OCR、Embedding、问答也不在阅读入口重新执行。

## 一致性不等于认证

SHA256、来源身份与产物检查用于发现变化，不是外部签名。COMPLETED_SOURCE_REPORTED 记录上游状态，不证明实验合格。文献 verified 不是原 PDF 独立核验，更不是事实真实。

案例文件不直接构造成当前可信 ResultSummary。重接匹配后仍需人工确认；换源或清除使旧关联失效。严格文献导入失败保留旧有效快照。C.1 原件不被派生结果覆盖，C.2A 和案例不新增数据库结果表。

## 可选能力和未完成能力

基础冻结程序排除 Torch/Transformers 等大型可选组件。Provider 需明确请求，不是报告导出的前提。路径检查、audit hook 或哈希不是完整操作系统沙箱。

C.2B-1 区间 API、C.2B-2A 合成传播不自动接入实测案例；MERGE-02A 自动执行冻结。公开发行许可和干净 Windows 验收见[状态](DELIVERY_STATUS.md)。
