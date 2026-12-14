# 项目作品集与面试准备

## 项目定位与业务问题

BioResearch Workbench 是面向抗体与蛋白质工程的本地科研决策支持工作台。序列分析、实验报告、文献证据与研究记录分散，难以核对来源和保留人工判断依据；项目通过只读结果合同、案例及报告整合它们，不假装科研身份已经自动验证。

实际技术栈：Python、PySide6、NumPy/SciPy、SQLite v3、严格 JSON、文件句柄和 SHA256、python-docx/lxml、GitHub Actions、PyInstaller。Inno Setup 仅完成候选编译，尚未实际安装卸载。BioLab/文献引擎仍是独立环境。

## 中文简历简介（约 100 字）

开发面向抗体与蛋白质工程研究的本地科研工作台，整合序列规则、动力学计算、独立实验报告和文献证据。实现来源核验、人工关联、案例保存恢复与 Word 报告，并通过跨平台源码 CI 及本机冻结运行验收。明确区分计算预测、用户声明和实验验证，保留公开发行许可限制。

## 三条技术成果

- 通过只读适配器整合两个独立科研工具，核验版本、受限目录、产物摘要与引文身份，不重写 4PL，不让 manifest 决定执行命令。
- 实现版本化案例、历史与当前隔离、来源重接及人工关联失效机制，在 Markdown/DOCX 分别标注预测、上游声明和研究者判断。
- 复用既有 C.1/C.2A API 接入 PySide6，在实际 Windows 冻结进程验证 SciPy、双进程恢复和报告导出，以跨平台源码 CI 保留回归边界。

## English résumé

Built a local-first antibody and protein-engineering research workbench with Python, PySide6, SciPy and SQLite. Integrated external experimental reports and literature evidence through validated read-only adapters, implemented explicit source associations and historical case restoration, and exported traceable Markdown/DOCX reports. Validated scientific workflows in an actual Windows frozen executable and maintained cross-platform source CI, separating computational predictions, user declarations and experimental evidence. Public binary release remains gated by licensing and clean-client qualification.

## 证据与 AI 辅助方式

基线 b7c144e 的[main CI 46144252223](https://github.com/jie4578/antibody-risk-assessment/actions/runs/46144252223)六项常规作业成功。本机冻结运行不等于远程 CI 执行 EXE；Setup 编译不等于安装验收。没有可核验商业用户、成本节省比例或企业部署数据，不应编入简历。

开发使用 AI 辅助代码、测试、审查和文档，以真实代码、运行日志和人工审核为依据。不能声称全部独立手写，也不能用生成解释代替实验验证；不虚构手写比例、开发效率或个人贡献数量。

## 十个工程深度问题

### 1. 为什么只读整合，不直接 import 三个项目？

BioLab 的 Python/NumPy 约束与冻结环境不同，工具也各有计划、审核和报告合同。只读适配器保留科学内核并统一阅读，避免依赖及执行混淆。自动执行没有已验证隔离后端，保持冻结。

### 2. 如何保护科学数据完整性？

用户授权结果目录，受限读取检查类型、版本、大小、路径、产物摘要和身份。原始与派生分离，不自动删点或把技术重复视为生物学重复；保存失败保留旧数据及 dirty state。这不是完整 OS 沙箱。

### 3. 哈希匹配为何不证明来源真实？

哈希回答字节一致性，不证明谁生成、是否捏造或实验有效。没有外部认证时只能记录上游声明。可编辑案例摘要不能直接恢复为当前可信结果。

### 4. 跨进程恢复如何处理信任？

先恢复历史，不自动读取保存路径。用户重接后核对身份、产物摘要和状态；完全匹配仍要重新确认关联，换源继续失效。用两个实际冻结进程验证，不用内存重建冒充重启。

### 5. 如何证明 SciPy 在冻结程序运行？

记录 EXE 和完整目录摘要，在实际 EXE 中执行 C.1/C.2A、least_squares、chi2 并核对结果与终态。源码 import、DLL 存在及 Frozen Integrity 各只证明部分合同。

### 6. 为什么 CI 成功不等于发行成功？

源码、installed wheel、源码 GUI、冻结 EXE、Setup 编译、实际安装和干净客户机分层验收。Hosted runner 不等于干净 Windows 人工验收，安装合同测试也不等于真实安装卸载。

### 7. 如何处理原生依赖与许可？

按实际收集的 DLL、版本、来源、LICENSE/NOTICE 和源码义务逐项核对。项目 MIT 不覆盖所有组件；MSVC 资格、iconv 重链接、Qt 源码提供仍阻断公开分发，确认框不等于取得授权。

### 8. 异步任务的关键风险？

旧 Worker 在换源/新案例后返回并污染当前结果。需绑定任务、会话和输入，旧回调不能清掉新任务忙碌状态。取消请求不能假称进程终止，故障注入比单一成功路径更有价值。

### 9. 如何解释引文组和 ELISA 中点？

引文按可靠文献、来源、物理页码和文本归组，没有字符偏移不能证明唯一出现，也不是独立实验数。C≈10 ng/mL 是合成标准曲线中点，不是未知样品浓度或亲和力。

### 10. AI 辅助中你承担什么责任？

明确合同、核对代码、执行反例、解释失败并保留证据。独立审查发现问题后保留 RED，按原断言复验 GREEN。对无法证明的隔离和许可选择禁用或阻断，不为进度写成 PASS。

## 展示范围

[演练](DEMO_WALKTHROUGH.md)、[架构](SYSTEM_ARCHITECTURE.md)、[交付状态](DELIVERY_STATUS.md)可辅助说明。视频脚本不是视频；候选二进制、第三方源码归档与私有审核日志不公开上传。
