# C.2A-D2A Step 02 — 独立依赖安装与实际 Windows onedir 构建

执行日期：2026-11-22（Asia/Shanghai）。
项目：`D:/Desktop-Archive/antibody_risk`。
基线 HEAD：`0a15ef0a639164822a40939c5a42270558b26a23`，未改变。
本报告记录实际执行，不用设计审查或旧 CI 代替本轮结果。

## 1. 结论

| 字段 | 实际结果 |
|---|---|
| IMPLEMENTATION_STEP_02 | **PASS_WITH_LIMITATIONS**：依赖与 onedir 构建实际成功，运行时闭包和严格无真实序列保证未完成 |
| PYTHON_VERSION | CPython 3.14.8，AMD64，64-bit，Py_GIL_DISABLED=0，GIL enabled=True |
| BUILD_VENV | `D:\Desktop-Archive\antibody_risk\dist\protein-engineering\c2a-d2a-step02-001\venv` |
| DEPENDENCY_INSTALLATION | PASS：40 个官方二进制 wheel，逐一上游 SHA256 匹配，完整哈希锁离线安装，pip check 通过 |
| SCIPY_SOURCE_IMPORT | PASS：NumPy 2.5.4 / SciPy 1.18.1；optimize、stats、least_squares 导入/可调用检查及 chi2.ppf 成功 |
| PYINSTALLER_BUILD | PASS，现有 build_windows.py 返回 0，约 67.91 秒 |
| ONEDIR_PATH | `D:\Desktop-Archive\antibody_risk\dist\protein-engineering\c2a-d2a-step02-001\build-001\onedir\AntibodyResearchWorkbench` |
| ONEDIR_SIZE | 255349834 bytes，约 243.52 MiB；1253 个文件 |
| NATIVE_DLL_STATIC_AUDIT | PASS_WITH_LIMITATIONS：222 个 PE，均为 x64，普通/延迟导入静态候选未解析数 0 |
| NATIVE_DLL_CLOSURE | STATIC_CANDIDATES_RESOLVED_RUNTIME_NOT_VERIFIED |
| NUMPY_SCIPY_OPENBLAS | 两套均收集，字节哈希与新 venv 的官方 wheel 安装文件相符；冻结进程加载路径尚未验证 |
| BUNDLE_CONTENT_AUDIT | 私有数据排除范围通过；存在既有公开序列示例，见第 5 节 |
| BUNDLE_SECURITY | PASS_WITH_LIMITATIONS；不得表述为已证明完全不含真实生物序列 |
| SOURCE_CODE_CHANGED | NO_THIS_STEP；仅保留 Step01 两项未提交配置改动 |
| WINDOWS_FROZEN_READINESS | **NOT_READY** |
| PUBLIC_DISTRIBUTION_ALLOWED | **NO** |
| NEXT_STEP_03_READY | YES_FOR_CONTROLLED_RUNTIME_TESTS；先验证实际加载、原七页、C.2A 科学路径和报告 |

没有执行冻结 EXE 或 GUI 端到端；FROZEN_C2A_WORKFLOW=NOT_EXECUTED。
也未运行可选基础 EXE smoke，不能把源码导入或构建成功解释为冻结计算通过。
未调用 Inno Setup、未生成 Setup、未上传 Artifact/二进制、未提交/推送/tag/Release。

## 2. 新环境、下载与安装证据

隔离工作目录：`D:\Desktop-Archive\antibody_risk\dist\protein-engineering\c2a-d2a-step02-001`。该目录此前不存在，未覆盖任何历史产物。
基础解释器：`E:/新建文件夹/python.exe`。
完整版本：`3.14.8 (tags/v3.14.8:8e6e75d, Sep 30 2026, 18:19:33) [MSC v.1944 64 bit (AMD64)]`。
venv 创建前通过该基础解释器再次核对版本、位数和标准 GIL；没有替换 Python。

新 venv 的 pip 为 **26.2.1**，由 venv/ensurepip 提供，安装前后相同。
没有升级开发环境或新环境的 pip。包版本解析固定保留 requirements-build 中全部直接依赖。
wheel 下载总量：337305974 bytes；没有 sdist，没有执行 SciPy/NumPy 原生源码编译。

实际步骤（完整参数见 logs 与 evidence 的 command JSON）：

```text
E:/新建文件夹/python.exe -I -B -m venv <本轮工作目录>/venv
<venv>/Scripts/python.exe -I -B -m pip download --only-binary=:all: --index-url https://pypi.org/simple --dest <wheelhouse> --no-input -v -r packaging/windows/requirements-build.txt
<venv>/Scripts/python.exe -I -B -m pip install --no-index --find-links <wheelhouse> --only-binary=:all: --no-compile --report <pip-install-report.json> --no-input -r <resolved-wheel-lock.txt> --require-hashes
<venv>/Scripts/python.exe -I -B -m pip check
<venv>/Scripts/python.exe -I -B -m pip freeze --all
```

每个 wheel 读取 METADATA/WHEEL，并按精确名称和版本查询官方 PyPI JSON；
文件名、yanked 状态和 SHA256 全部核对。wheel-manifest 保存 40 个实际文件的版本、
兼容标签、文件 URL、元数据 URL、大小、SHA256 和完整 Requires-Dist。
离线安装报告的 40 个归档摘要再次与这些 wheel 核对，未静默改换版本。
pip 下载缓存、临时目录、PyInstaller 缓存和用户 profile 均独立置于本轮目录。
构建子环境移除了继承的 API 密钥变量并隔离用户配置；日志不输出其原值。

实际解析结果（pip 自身另见 freeze 文件）：

| 包 | 版本 |
|---|---|
| altgraph | 0.17.5 |
| annotated-types | 0.8.0 |
| anyio | 4.16.0 |
| et_xmlfile | 2.0.0 |
| h11 | 0.16.0 |
| httpcore2 | 2.16.2 |
| httpx2 | 2.16.2 |
| idna | 3.20 |
| jaraco.classes | 3.4.0 |
| jaraco.context | 6.1.2 |
| jaraco.functools | 4.6.0 |
| jiter | 0.19.0 |
| keyring | 25.7.0 |
| more-itertools | 11.2.1 |
| numpy | 2.5.4 |
| openai | 3.46.0 |
| openpyxl | 3.1.5 |
| packaging | 26.3 |
| pandas | 3.1.1 |
| pefile | 2024.8.26 |
| pillow | 13.0.0 |
| pydantic | 2.14.4 |
| pydantic_core | 2.50.5 |
| pyinstaller | 6.22.3 |
| pyinstaller-hooks-contrib | 2026.10 |
| PySide6 | 6.12.0 |
| PySide6_Addons | 6.12.0 |
| PySide6_Essentials | 6.12.0 |
| PySide6_Pdf | 6.12.0.140 |
| PySide6_WebEngine | 6.12.0.140 |
| python-dateutil | 4.0.0 |
| pywin32-ctypes | 0.2.3 |
| scipy | 1.18.1 |
| setuptools | 84.2.1 |
| shiboken6 | 6.12.0 |
| sniffio | 1.3.1 |
| truststore | 0.10.5 |
| typing_extensions | 4.16.0 |
| typing-inspection | 0.4.5 |
| tzdata | 2026.6 |

## 3. 实际源码导入与构建命令

在新 venv 内真实导入 numpy、scipy、scipy.optimize、scipy.stats；
least_squares 可调用，`chi2.ppf(0.95,1)=3.841458820694124`。
独立 2×2 对角线性系统求解得到 [1,2]，用于基础 NumPy/BLAS 兼容性检查。
这是合成 ABI 初检，不是 C.2A 参数拟合或冻结 EXE 验收。
导入探针禁止 socket/DNS，记录调用数 0；没有加载模型、训练或调用 Provider。
Windows 模块枚举记录两套 OpenBLAS 从新 venv 加载，详见 source-import.json；
不能把该源码进程路径写成冻结进程加载路径。

实际构建命令：

```powershell
& 'D:\Desktop-Archive\antibody_risk\dist\protein-engineering\c2a-d2a-step02-001\venv\Scripts\python.exe' -B 'D:\Desktop-Archive\antibody_risk\tools\build_windows.py' --output 'D:\Desktop-Archive\antibody_risk\dist\protein-engineering\c2a-d2a-step02-001\build-001'
```

未传 --iscc。PyInstaller 为 6.22.3，hooks-contrib 为 2026.10。
只使用现有 spec 和现有 SciPy/NumPy hooks；没有修改快照、EXE、DLL 或追加收集规则。
构建日志实际包含 hook-scipy、linalg、special、spatial、stats、sparse 等处理。
138 个快照来源文件逐项复核哈希，与构建时工作树匹配；两份脏 CLI 不在快照中。
source_head 不能单独描述这个含 Step01 未提交改动的构建，必须连同 source_sha256 使用。

主 EXE：`D:\Desktop-Archive\antibody_risk\dist\protein-engineering\c2a-d2a-step02-001\build-001\onedir\AntibodyResearchWorkbench\AntibodyResearchWorkbench.exe`。
SHA256：`300cac18c870e1bae75211d20f8907b53090e1636a07f70b45f415be94f71e7d`。
完整 1253 个文件的相对路径、大小及 SHA256 已归档。

## 4. 实际原生 DLL 审计及未决项

检查了 222 个 PE 的 machine、普通导入表、延迟导入表、bundle/系统候选；
没有发现非 x64 PE、PE 解析失败或未解析的静态导入。
OS API-set 合约单独标记，未将它们当成必须从网上复制的 DLL。
静态候选存在不等于实际 Windows 搜索顺序、延迟路径、特定 Win10 系统兼容性或 ABI 已通过。

实际收集 NumPy 扩展 13 个、SciPy 扩展 82 个，
PYZ 中 SciPy 纯 Python 模块 465 个；不是所有已安装 SciPy 文件都必须进包。
两套 BLAS/LAPACK：

| 相对 onedir 路径 | bytes | SHA256 |
|---|---:|---|
| `_internal/numpy.libs/libscipy_openblas64_-ed4f167a5330424524f45258e7ca2c8d.dll` | 20589056 | `ed4f167a5330424524f45258e7ca2c8d7f03c0cba1f30ee4985553ac1f88ecf8` |
| `_internal/scipy.libs/libscipy_openblas-197ee2fc9b4d071f7e048078cac74115.dll` | 20262912 | `197ee2fc9b4d071f7e048078cac741151a6585d871061cf5f88c0c73e31963a5` |

两者来源均经 COLLECT TOC 和新环境文件摘要对应；没有合并/替换或改名。
未观察到单独命名的 libgfortran/libquadmath/libgcc_s 文件，不表示不存在静态运行库；
继续保留 wheel 中 GCC runtime/Exception、BLAS/LAPACK 许可，不宣称其全部属于 BSD。
SciPy/NumPy 的原始许可已由现有 notices 机制收集；这不关闭 MSVC 再分发权利门槛。

**同名运行库待验证**：4 个重复 basename 组，对应 171 次导入候选引用，
不是 171 个重复 DLL。根目录 VCRUNTIME140 / VCRUNTIME140_1 为 14.51.36247.0，
PySide6/shiboken6 中为 14.44.35211.0，哈希也不同。
NumPy/pandas 的同名 hashed MSVCP140 是同字节 14.40.33810.0；
PySide6/shiboken6 MSVCP140 同版本但不同哈希。
所有原件保留，没有人工复制系统 DLL；实际加载来源与潜在冲突须在 Step03 核验。

**保留两项 hidden-import 警告**：

1. jinja2：来自 pandas.io.formats.style 的 hook；新环境本就未安装这个可选依赖。
   本项目 C.2A HTML 使用标准库 html.escape，不依赖 Styler/Jinja2；尚未验证冻结启动/报告。
2. scipy.special._cdflib：现有 hook 按 SciPy>=1.13 请求这个内部扩展，
   但该名字在已安装 1.18.1 wheel 中也不存在；源码 stats/chi2 导入和计算通过。
   这不是已证明的冻结成功，也不能将警告直接改写成无风险。

完整 warn-workbench.txt 保留，未压制警告、未安装额外包或修改科学阈值来“变绿”。
这两项及运行库加载都进入 Step03；如真实冻结路径失败，应先定位，不在本轮自动修 spec。

## 5. 内容与数据安全审计

原构建脚本 audit_bundle 返回 forbidden_files=[]。
独立审计中，禁止的数据库/工作簿/模型文件、训练/验证模块、.env/个人 settings、
高风险凭据模式命中均为 0；torch、transformers、sklearn、gradio、ml、validation、pytest
等未进入 PYZ。wheel 环境里安装 Qt WebEngine/PDF 元包不表示它们进入最终冻结模块。
上述检查采用路径/模块/格式/凭据模式及明确源码来源，不是完整安全扫描或秘密检测证明。

**公开序列示例例外**：现有构建白名单仍打包 `_internal/examples/example_antibodies.csv`，
与仓库文件逐字节相同，SHA256 为
`bb87592ffe766c2932a1bb84f453b43455f39ae1457de81e5924d08e70c5ba84`，含 7 行 VH/VL 示例。
没有读取私人数据库或把手工工作簿加入包；但“来自公开仓库”不能证明每条序列生物学上
都是合成的，因此严格的“无任何真实抗体/酶序列”条件 **NOT_ESTABLISHED**。
本轮未擅自修改这个既有白名单，也未把该限制隐藏成完全安全通过。
若产品要求包内零序列，需后续明确替换/移除公开示例并另行验收，不能事后修改本次产物。
九份蛋白质模板仅为已核验表头；其余 CSV 清单见 bundle-security.json。

PUBLIC_DISTRIBUTION_ALLOWED=NO：MSVC 分发权利、最终许可和干净系统验收仍未完成。
本轮没有网络 Provider/训练功能测试；构建只分析/打包代码，没有调用科学拟合工作流。
没有执行已安装产品、重装或卸载，没有修改注册表或用户全局运行库。

## 6. 证据索引与停止点

全部本轮证据：`D:\Desktop-Archive\antibody_risk\dist\protein-engineering\c2a-d2a-step02-001`。

| 路径（相对本轮目录） | 内容 |
|---|---|
| evidence/base-python.json；create-venv.json | 基础 Python/GIL/架构与 venv 命令/退出码 |
| evidence/build-environment.json；pip-freeze.txt | 新环境平台、版本、完整安装清单 |
| evidence/wheel-manifest.json；wheel-SHA256SUMS.txt；resolved-wheel-lock.txt | 40 个实际 wheel 来源、依赖、标签及哈希锁 |
| evidence/pip-install-report.json；logs/pip-download.log；pip-install.log；pip-check.log | 完整解析/下载/离线安装和一致性结果 |
| evidence/source-import.json；logs/source-import.log | 真正导入、合成 ABI 及源码进程 DLL 路径 |
| evidence/pyinstaller-build-command.json；logs/pyinstaller-build.log | 实际命令、退出码、完整 PyInstaller 日志 |
| logs/hiddenimports-and-dll-collection.log；build-001/work/workbench | hooks/hiddenimports、warn、xref、Analysis/PYZ/COLLECT TOC |
| build-001/build_manifest.json | 构建版本/HEAD、138 个源码哈希、依赖及原有包审计 |
| evidence/onedir-file-manifest.json；onedir-SHA256SUMS.txt | 1253 个产物文件、大小、完整 SHA256 |
| evidence/DLL-inventory.json；native-static-audit.json | 实际 PE/imports、来源及静态解析边界 |
| evidence/runtime-duplicate-review.json；hiddenimport-warning-review.json | 同名运行库版本/来源及警告核查 |
| evidence/bundle-security.json；build-source-and-license-verification.json | 模块/敏感文件/公开样例例外、源码/许可证据 |
| evidence/protection-before.json；protection-after.json；STEP02_RESULT.json | 工作区保护和最终结构化结果 |

421 个既有内容哈希和 171650 个历史文件 size/mtime 保持不变；
Step01 的两项 diff 原样保留，科学代码、SQLite v3、冻结模型与旧审核报告未修改。
本轮除新 dist 工作目录外只新增本文档；索引空，HEAD 不变。

NEXT_STEP_03_READY=YES_FOR_CONTROLLED_RUNTIME_TESTS：可在单独授权后对本次确切 exe
进行实际进程内的 SciPy/NumPy/DLL 探测、七页及 C.1→C.2A→报告闭环合成验收。
须重点验证运行库绑定和两项警告涉及的路径；不得把后续安装或发布默认包含在授权内。
若要求“零序列包”或出现真实运行时依赖冲突，应先关闭相应阻断再宣称完全通过。

WINDOWS_FROZEN_READINESS=NOT_READY；FROZEN_C2A_WORKFLOW=NOT_EXECUTED。
本轮完成 Step02 后停止，不继续 Step03，不生成安装器，不提交、不推送、不发布。
