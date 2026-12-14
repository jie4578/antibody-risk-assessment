# 最终交付状态

BioResearch Workbench / 生物科研决策支持工作台 · **4.1.0rc2 候选版**

2026-11-28；源码基线 b7c144e9b60b17abc0d49e66ed8741464fb3bca7。工程源码、本机运行、公开分发独立管理，历史报告不改写。

| 状态 | 已完成事实 | 不能推断 |
| --- | --- | --- |
| SOURCE_DELIVERY_STATUS | 主要整合已合并；[main CI 46144252223](https://github.com/jie4578/antibody-risk-assessment/actions/runs/46144252223) 六项常规作业成功 | 04C 本地提交不等于推送或发行 |
| LOCAL_FROZEN_RUNTIME_STATUS | YES；八页、C.1/C.2A、chi2、双进程恢复、Markdown/DOCX；既有 Word 10 页渲染验收 | 不代表所有客户机 |
| INSTALLER_BUILD_STATUS | YES；现有 Setup 编译成功、未签名 | 不等于执行安装 |
| INSTALLER_RUNTIME_STATUS | NO / NOT_TESTED | 合同测试不等于安装卸载 |
| CLEAN_WINDOWS_STATUS | NO / NOT_TESTED；Win10/11 未验收 | 开发机不能外推 |
| LICENSE_CLOSURE_STATUS | NO；实际发行义务仍未闭合 | DLL 存在不证明权利 |
| PUBLIC_DISTRIBUTION_STATUS | NO / NOT_AUTHORIZED | 不提供候选下载，不启用发行权利确认 |

## 候选身份

| 产物 | 规格 |
| --- | --- |
| onedir | 1316 文件，264449822 bytes，约 252.199 MiB，仅此候选 |
| EXE SHA256 | `c594aed97d948f898169186368deba01ed9ed64ce0a5d4ed931abfe7f0071e08` |
| Setup | 78208699 bytes，约 74.586 MiB，未签名 |
| Setup SHA256 | `bfe5b39efb61465e5ecac656b9d321232af81f290f8c368495a31acde2edba78` |

04C 没有重新构建或安装，本页不承载下载。

## 验证层级

历史本地证据：04B-2 定向回归 255 passed；04B-3-FINAL 54 passed，其中安装合同 33 passed，不能再累加成 87。Windows PowerShell 5.1/7 合同已验证。这些不是 04C 新执行数量。

04B PR 的[CI 46143017332](https://github.com/jie4578/antibody-risk-assessment/actions/runs/46143017332)与上述 main CI 分别记录。远程源码 smoke 和 Frozen Integrity 不证明执行了本机 EXE。本轮无需重训、重新评价封存数据或运行无关全量回归。

04C 实际补演序列、突变、C.2A、两个只读导入、人工关联、保存、Markdown/DOCX。MP4 和中文语音未生成，提供真实截图、170 秒脚本/字幕和竖屏脚本，不冒充成片。

## RELEASE_BLOCKERS

1. MSVC 再分发资格：核对实际组件来源、授权主体和适用条款，不能用本机存在 DLL 作为依据。
2. iconv 精确对应源码、补丁及重链接材料：核对实际实现和链接义务，不凭文件名认定。
3. Qt/PySide 对应源码提供、通知与义务：本地已有归档和摘要，不等于实际分发义务完成。
4. 最终实际候选许可闭包：Python、NumPy、SciPy、BLAS/LAPACK、Qt、lxml、python-docx、PyInstaller 等逐项核对；项目 MIT 不覆盖它们。
5. 干净 Windows 10/11 安装卸载：包括依赖、GUI、快捷方式、注册项、升级重装和卸载保留科研数据。
6. Setup 未签名：签名、来源验证和发布渠道待维护者决定。

## 保留边界

MERGE-02A 冻结，外部引擎独立。案例可编辑、来源显式重接、关联人工重确认。新文件保存需支持硬链接，不承诺未经验证的 FAT32/exFAT/网络盘兼容。原 PDF、科学事实及真实样品身份没有独立认证。

公开二进制发行是后续独立维护任务，不阻止已核验源码文档交付。本轮不推送、不创建 Release、不上传候选包。
