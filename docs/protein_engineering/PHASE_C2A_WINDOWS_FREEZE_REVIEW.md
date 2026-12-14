# Phase C.2A-D2 Windows SciPy 冻结包可行性审查

审查日期：2026-11-22（Asia/Shanghai）。
基线：`0a15ef0a639164822a40939c5a42270558b26a23`。
本地 HEAD 与本地跟踪的 origin/main 均为该 SHA；索引为空。
本轮仅新增本文档；未安装依赖、下载 wheel、构建、执行安装器或修改代码。

## 1. 结论与授权边界

| 项目 | 结论 |
|---|---|
| REVIEW_STATUS | PASS_WITH_LIMITATIONS：设计可行，尚无含 SciPy 的冻结运行证据 |
| SCIPY_COMPATIBILITY | CANDIDATE_MATRIX_CONFIRMED：标准 CPython 3.14 Windows x64 wheel 存在，元数据范围匹配 |
| PYINSTALLER_READINESS | NOT_READY：spec 仍排除 SciPy，当前构建依赖未固定 SciPy/hooks，尚未构建验证 |
| NATIVE_DEPENDENCIES | PARTIAL_INVENTORY：已查本地 DLL、位数、部分 PE 依赖；最终冻结闭包未核实 |
| THIRD_PARTY_LICENSES | INCOMPLETE / PUBLIC_DISTRIBUTION_BLOCKED |
| MSVC_REDISTRIBUTION_RIGHTS | UNCONFIRMED / RELEASE_BLOCKER，未获得新的授权证据 |
| FROZEN_C2A_TEST_PLAN | DESIGNED，待单独批准后实施和执行 |
| CLEAN_WINDOWS_ACCEPTANCE | NOT_PERFORMED |
| WINDOWS_FROZEN_READINESS | NOT_READY |
| IMPLEMENTATION_READY | READY_FOR_SCOPED_IMPLEMENTATION：仅可供下一轮独立批准的本机实施与测试；不是构建/上传/发布授权 |
| RELEASE_BLOCKERS | 原生闭包、许可权利、真实冻结端到端、安装和干净系统验收仍未关闭 |
| GIT_STATUS | HEAD 不变、索引空；仅本文新增，既有无关修改保留 |

允许继续设计下一轮最小实施任务，不允许把源码 CI 或 wheel 导入通过写成冻结 C.2A 通过。
冻结/安装/公开分发分别设门槛；尤其不能把维护者勾选确认等同于已取得 Microsoft 或 Qt 授权。

## 2. 实际配置与依赖差距

本次逐项阅读：`packaging/windows/workbench.spec`、`requirements-build.txt`、
`installer.iss`、`tools/build_windows.py`、`pyproject.toml`、
`docs/WINDOWS_THIRD_PARTY_AUDIT.md`、`docs/WINDOWS_DELIVERY_ACCEPTANCE.md`、
`.github/workflows/ci.yml`、`.github/workflows/windows-installer.yml`、
`desktop/widgets/protein_mm_fit.py`、`desktop/protein_mm.py`、
`desktop/installation_smoke.py`、`protein_engineering/mm_kinetics.py`，
并只读检查已有许可清单、其他蛋白质计算模块及正式测试。

| 路径/模式 | 当前实现 | C.2A 冻结差距 |
|---|---|---|
| pyproject.toml | 核心依赖含 numpy>=1.21、scipy>=1.7；Desktop extras 含 PySide6；应用仍支持 Python>=3.10 | 通用依赖范围不是 Windows 冻结版本锁，不应为冻结包收紧所有源码用户的 Python 要求 |
| requirements-build.txt | PyInstaller 6.22.3、PySide6 6.12.0、NumPy 2.5.4 等直接版本已固定 | 未列 SciPy；hooks-contrib 和多数传递依赖未固定；不能依赖构建机偶然已安装的包 |
| workbench.spec | onedir、动态 Qt、UPX 关闭；收集 desktop/protein_engineering 等子模块 | `scipy` 在全局 excludes 中；没有 SciPy copy_metadata；未核验新的 DLL/数据闭包 |
| build_windows.py | 明确源码/模板白名单；排除两份脏 CLI、用户库、模型；清理 PATH 后构建；收集 notices 和版本清单 | 需扩展数值 wheel/原生文件来源证据及实际冻结验收；现有 manifest 没有完整运行时加载证明 |
| installer.iss | 递归安装整个 onedir；当前用户权限；保留用户数据；MinVersion=10.0；x64compatible | 一般不需增加 SciPy 专属 [Files]；最低 OS 和目标架构声明需细化，不代表所有 Win10 构建或 ARM64 均支持 |
| Windows 安装 CI | 手动 workflow_dispatch、Python 3.14.8、windows-2022；受控上传门槛 | 当前 smoke 不计算 C.2A；Windows Server hosted runner 不能替代 Win10/11 干净系统 |
| 普通 CI | SAFE_CI 应用、wheel、只读冻结完整性 | 不是 PyInstaller exe、不是安装器验收；本轮不修改训练/Live 隔离策略 |

### 2.1 运行时的真实触发链

`MainWindow → 第七页 → MMFitPanel → desktop.protein_mm → 原 C.2A API`。
页面导入阶段不导入 SciPy；所选已保存 C.1 记录先只读核验，再由 Worker 调用
`numerical_dependencies()` 导入 NumPy、SciPy、`scipy.optimize.least_squares`。
依赖可用且研究审核完成后，`run_fit()` 调用原 `fit_michaelis_menten()`；
该内核自身在资格检查后延迟导入 NumPy/SciPy。

C.1 初始速率模块的数学计算为标准库实现；Qt 曲线与残差使用 QPainter，不需要 Matplotlib。
当前依赖探测捕获 ImportError/OSError/RuntimeError，显示 C.2A 不可用并禁用拟合；
不制造 Km/Vmax。已有源码缺依赖测试通过的事实不覆盖所有 DLL 加载故障或进程级崩溃。

注意打包静态闭包：spec 的 `collect_submodules('protein_engineering')` 也覆盖
`mm_uncertainty.py` 和 `measurement_propagation.py`。
它们分别包含 scipy.optimize/scipy.stats 导入，因此不能承诺仅收集 optimize 就足够，
也不能为减小体积随意删除这些依赖。收集模块不等于启用 C.2B UI、运行 MC 或训练模型。

### 2.2 本机观察不是新的构建验收

只读取 `dist/4.1.0rc2/venv-build/Scripts/python.exe` 的解释器和包元数据：
CPython 3.14.8、AMD64、NumPy 2.5.4、SciPy 1.18.1、PySide6/shiboken6 6.12.0。
该目录当前未安装 PyInstaller 和 pyinstaller-hooks-contrib；不能因目录名含 venv-build
就声称其是已经就绪的构建环境。本轮没有补装。

前次精确基线的 [CI 44919996380](https://github.com/jie4578/antibody-risk-assessment/actions/runs/44919996380)
六个必需作业成功，是既有源码/wheel 证据，不是本轮新增测试。
旧冻结产物和历史 Release 也不能转移为新 C.2A 安装包的通过证据。

## 3. 候选版本组合与官方元数据

首选评估组合：官方标准 GIL CPython **3.14.8 x64**，NumPy **2.5.4**，
SciPy **1.18.1**，PyInstaller **6.22.3**，hooks-contrib **2026.10**，
PySide6/shiboken6 及 Qt 组件 **6.12.0**；其余直接依赖沿用已有固定版本。
这是候选组合，不是已验证冻结锁。hooks 版本应在后续完整依赖锁中显式固定并复验。
不切换到 free-threaded `cp314t`、32 位、ARM64 或 Anaconda；不擅自更新 Python 补丁。

2026-11-22 只读获取官方 PyPI JSON，核对字段 `requires_python`、`requires_dist`、
文件标签、大小、SHA256、yanked 与上传时间；以下文件均未标记 yanked。
没有下载这些 wheel，也没有把本机安装内容宣称为已经与上游 wheel 逐字节核对。

| 包 | Python/依赖范围 | 候选 wheel | 字节数 | 上游声明 SHA256 |
|---|---|---|---:|---|
| SciPy 1.18.1 | Python>=3.12；NumPy>=2.0.0,<2.8 | scipy-1.18.1-cp314-cp314-win_amd64.whl | 37362755 | 78a0d7c918e74a232394117160e7e3db503377572a45bcef8826e4ab8a35feba |
| NumPy 2.5.4 | Python>=3.12 | numpy-2.5.4-cp314-cp314-win_amd64.whl | 12703552 | 2ca144f15135b6212a5c47b1e2aeca6e412f102f95a2d5d88d8aec77eb255de3 |
| PyInstaller 6.22.3 | Python>=3.8,<3.16；hooks-contrib>=2026.7 | pyinstaller-6.22.3-py3-none-win_amd64.whl | 1454907 | 500bd58c7bf7e584a8435adccbd763a0b918d5c12b08d74ff50fd79b2915458b |
| hooks-contrib 2026.10 | Python>=3.8 | pyinstaller_hooks_contrib-2026.10-py3-none-any.whl | 463652 | dfc3cde20a7ce6c92e803016e66eed4b7050467e2c5f886a3745d89b258c6d6d |
| PySide6 6.12.0 | Python>=3.10,<3.16；Qt 组件须配套 | pyside6-6.12.0-cp310-abi3-win_amd64.whl | 578958 | 31a8d2893f2f28ab483b1534dde0438f27af6e234593de30425cb4729052d8f8 |

SciPy wheel 上传时间为 2026-08-21T23:26:11.366610Z；NumPy 为
2026-10-10T20:04:00.280086Z。版本元数据满足条件，不等于运行 ABI 已验证。
来源：[SciPy JSON](https://pypi.org/pypi/scipy/1.18.1/json)、
[NumPy JSON](https://pypi.org/pypi/numpy/2.5.4/json)、
[PyInstaller JSON](https://pypi.org/pypi/pyinstaller/6.22.3/json)、
[hooks JSON](https://pypi.org/pypi/pyinstaller-hooks-contrib/2026.10/json)、
[PySide6 JSON](https://pypi.org/pypi/PySide6/6.12.0/json)。

NumPy 2 的 ABI 与 1.x 有断点，不能混入旧扩展或从其他环境搬运 DLL；
后续应在独立标准 Python venv 使用哈希锁及二进制 wheel，并记录所有传递包/Qt 子包。
SciPy 1.18.1 的 Python>=3.12 限制只适用于这个冻结 profile；不得直接将它施加到
仍支持 3.10/3.11 的通用源码 CI。
参考 [NumPy ABI 说明](https://numpy.org/doc/stable/release/2.0.0-notes.html)。

Qt 6.12 官方列出 Windows 10 1809+ 与 Windows 11 x86_64；Python 3.14 文档支持
Windows 10 及以上。实际产品还需验证具体 OS 构建、CPU 指令集和显示驱动。
现有 MinVersion=10.0 不编码 Qt 的 1809 下限；x64compatible 可能允许 ARM64 仿真，
不能据此扩大支持承诺。后续 OS 声明/安装器变更应单独核对。
来源：[Qt 平台表](https://doc.qt.io/qt-6/supported-platforms.html)、
[Python Windows 平台](https://docs.python.org/3.14/using/windows.html)。

## 4. 原生依赖、hooks 与诊断

### 4.1 已有本机文件观察

以下由已安装包 RECORD 文件清单和只读 PE import 表获得，未加载 DLL，未执行拟合。
PE machine 均为 0x8664。只检查普通导入表，不构成完整延迟加载/动态加载闭包认证。

| 文件/组件 | 大小及摘要 | 解释 |
|---|---|---|
| scipy.libs/libscipy_openblas-197ee2fc9b4d071f7e048078cac74115.dll | 20262912 bytes；SHA256 197ee2fc9b4d071f7e048078cac741151a6585d871061cf5f88c0c73e31963a5 | SciPy 自带 BLAS/LAPACK；本机配置报告 OpenBLAS 0.3.31.dev、32 位整数接口 |
| numpy.libs/libscipy_openblas64_-ed4f167a5330424524f45258e7ca2c8d.dll | 20589056 bytes；SHA256 ed4f167a5330424524f45258e7ca2c8d7f03c0cba1f30ee4985553ac1f88ecf8 | NumPy 自带独立 ILP64 OpenBLAS，配置报告 0.3.34.106.0 |
| numpy.libs/msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll | 575056 bytes；SHA256 a4c2229bdc2a2a630acdc095b4d86008e5c3e3bc7773174354f3da4f5beb9cde | 普通导入表引用 VCRUNTIME140.dll、VCRUNTIME140_1.dll 和 UCRT API sets |

两套 BLAS 不是可随意互换的重复项，不能改名、合并或删除其中一套来减小体积。
两份 BLAS 的普通导入表主要为 KERNEL32/UCRT；这不能证明其内部没有静态链接的
GCC/Fortran 运行库。wheel LICENSE 明确列出相关组件，许可审查不能只看独立 DLL 数量。
本地哈希只是内容标识，不证明实验来源真实性，也不替代官方制品/签名核对。

### 4.2 PyInstaller 最小策略（仅建议）

已只读检查官方固定标签的
[hook-scipy.py](https://raw.githubusercontent.com/pyinstaller/pyinstaller/v6.22.3/PyInstaller/hooks/hook-scipy.py)、
[hook-numpy.py](https://raw.githubusercontent.com/pyinstaller/pyinstaller/v6.22.3/PyInstaller/hooks/hook-numpy.py)、
[hook-scipy.linalg.py](https://raw.githubusercontent.com/pyinstaller/pyinstaller/v6.22.3/PyInstaller/hooks/hook-scipy.linalg.py)。
它们分别处理 SciPy 外部 delvewheel 库、NumPy 原生库及 linalg 的隐藏导入。
SciPy hook 还识别 1.18 的 `_external.array_api_compat` 路径及 `_cyutility`。
这支持首轮采用标准 hooks 的方案，不证明该版本组合已冻结成功。

建议顺序：固定构建环境 → 仅移除全局 scipy 排除 → 添加 SciPy metadata →
让标准 hooks 分析 → 审查 Analysis/COLLECT/PYZ TOC 和实际 exe →
仅在证实缺失后补充最小 hook/hidden import。
不要直接使用 collect_all('scipy')，不要复制整个 site-packages，也不要批量删未知警告。
单独 collect_dynamic_libs('scipy') 不覆盖包目录旁的 scipy.libs；若标准 hook 未收齐，
按官方 helper 合并 `collect_delvewheel_libs_directory('scipy', datas=..., binaries=...)`，
保留相对目录和 load-order 数据，防止重复收集与同名库串用。
来源：[hooks API](https://pyinstaller.org/en/stable/hooks.html)。

预期需核对的路径包括 scipy.optimize 及其原生优化模块、scipy.linalg/
cython_blas/cython_lapack、稀疏/特殊函数依赖和上面说明的 stats 闭包。
具体私有模块名称由固定 SciPy 版本实际导入链和 TOC 决定，不把猜测列表当作完整清单。
维持 torch、transformers、huggingface_hub、sklearn、gradio、validation、模型等排除规则。
继续排除不使用的 Qt 大模块；不以新增 SciPy 为由启用 ML、C.2B UI 或 MC 实验功能。

### 4.3 缺失 DLL 和性能诊断

下一轮保存 PyInstaller 警告、xref/TOC、hook 选择及 hook 文件摘要；
只对可解释的可选导入警告列白名单。检查所有 .pyd/.dll 的位数、依赖图和实际加载路径。
冻结诊断应记录 sys.frozen、_MEIPASS、NumPy/SciPy 版本、阶段和安全错误类型，
并证明 SciPy 及 OpenBLAS 从该 bundle 加载，未借用 Conda/系统 Python 的 DLL。
必要时在隔离诊断构建使用 imports/console 日志；不把用户序列、配置或密钥写入日志。
不能从互联网下载“缺失 DLL”或自动修改全局 PATH。

本机 SciPy 全部已安装 .pyd/.dll 共 107 个、76355072 bytes（约 72.8 MiB）；
官方 wheel 压缩大小约 35.6 MiB。二者都不是 onedir/Setup 的实际增量。
NumPy 已在旧包中；两套 BLAS、stats 闭包、Python 数据和压缩率决定最终体积。
本轮没有体积/启动时延实测，不能承诺“仅增加多少 MB”或“启动不受影响”。

未来记录同机旧候选/新候选的 onedir、ZIP、Setup 大小、DLL 数、构建时间、
进程到七页可用时间、首次依赖探测和首次 7 点拟合时间及峰值内存。
执行前固定机器/OS/CPU/电源/线程设置、冷/热启动定义、各重复次数及性能门槛；
不得看到结果后修改门槛。保留延迟导入，避免对原六页强制提前加载 SciPy。

## 5. 第三方许可与公开分发阻断

| 组件 | 已核实材料/规则 | 尚需完成 |
|---|---|---|
| CPython | 原构建脚本复制精确解释器 LICENSE.txt；PSF 及所带第三方条款 | 对最终 Python DLL/标准库/OpenSSL 等逐项对应原许可，升级时重审 |
| NumPy | 已安装 2.5.4 的许可证树含 BSD 及多种第三方条款 | 核对最终冻结原生文件和 wheel 来源；不能只写项目级 BSD 标签 |
| SciPy | 项目 BSD-3-Clause；本机 wheel LICENSE 另列 OpenBLAS、LAPACK、GCC runtime | 新增最终 wheel notices/组件映射、版本来源及完整例外审阅 |
| OpenBLAS/LAPACK | wheel 列出 BSD-3-Clause 和 BSD-3-Clause-Open-MPI | 保留原版权、条件、免责声明；确认实际捆绑版本/整数接口/上游来源 |
| GCC runtime | wheel 列 GPL-3.0-or-later WITH GCC-exception-3.1 | 按实际二进制和例外适用条件审阅；不是“所有东西都是 BSD”，也不直接推断应用必须 GPL |
| PySide6/shiboken/Qt | 既有工程采用 LGPLv3 动态链接方案，保留文本/替换和调试权利 | 对实际 Qt DLL/插件、对应源码材料和通知重新核对；商业备选文本不代表已获商业授权 |
| PyInstaller | bootloader 例外支持应用分发，其他依赖许可独立适用 | 固定工具/hooks 版本和许可；不把该例外当作 SciPy/Qt/MSVC 的授权 |
| Inno Setup | 原有编译器来源和声明流程 | 不改许可；安装器承载的第三方义务不能由编译成功代替 |
| MSVC/UCRT | 原审核明确维护者“没有或不确定”适用许可；本机 NumPy 已有 MSVC 依赖 | **公开分发阻断**：核对分发权、具体运行库版本/来源、适用条款和清单；无新的授权证据 |

本机 SciPy 许可证摘要（不是授权证明）：
`scipy-1.18.1.dist-info/LICENSE.txt`，SHA256
`f0f5c56b298ec9795df1199edc328a987242716d14a1bde6813112e22dc15f99`；
另有 `_uarray/LICENSE`、`fft/_duccfft/LICENSE.md`、`integrate/LICENSE_DOP`、
`spatial/qhull_src/COPYING_QHULL.txt`。最终收集子集必须核对其实际第三方范围。

`tools/build_windows.py::notices()` 按构建环境分发包收集 LICENSE/LICENCE/COPYING/NOTICE，
所以安装 SciPy 后具有收集这些文件的基础；但自动生成 inventory 不是完整法律审核，
也不能证明其 wheel 内所有静态组件都已登记。现有 native/source_manifest.json
和 WINDOWS_THIRD_PARTY_AUDIT.md 尚未覆盖新的 SciPy/BLAS 分发闭包。

新增 wheel 来源/许可证索引应与 Qt 原有源码/NOTICE 机制协调，按实际义务提供材料；
不要泛称 BSD 的 SciPy 必须随包交付全部源码，也不要遗漏 GCC 例外的适用审查。
若扩展 native/source_manifest.json，其格式必须适配 collect_native_notices.py：当前 tar/text
处理不能直接当作 wheel ZIP 解析器；只读现成 LICENSE 可用原 notices 路径，wheel 哈希另记。
如确需扩展收集器，应另加合成归档测试，不自动下载未核验归档。

Microsoft 官方说明 VC++ 运行库包及单个二进制的分发受适用许可限制。
来自官方 wheel、选择工作流 distribution_rights_confirmed 或保留原 DLL，都不能代替
维护者证明自己具备适用分发权利。也不应宣称只安装免费 Build Tools 或改用系统 DLL
就已经关闭这个问题；外置官方运行库路线也需单独审核、验收与产品授权。
见 [Microsoft 分发规则](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170)。

其他依据：[SciPy 固定版本许可](https://raw.githubusercontent.com/scipy/scipy/v1.18.1/LICENSE.txt)、
[Python 许可](https://docs.python.org/3.14/license.html)、
[Qt LGPL](https://doc.qt.io/qt-6/lgpl.html)、
[Qt for Python 第三方许可](https://doc.qt.io/qtforpython-6/licenses.html)、
[PyInstaller 例外](https://pyinstaller.org/en/stable/license.html)。
在线滚动文档用于规则说明，不能代替精确 wheel 随附许可和固定版本的最终材料。
GNU 例外网页本轮抓取未成功；已检查 wheel 随附全文，其具体适用性仍待许可复核。

## 6. 分层验收矩阵（尚未执行）

| 层 | 环境与操作 | 必须达到的证据 | 当前状态 |
|---|---|---|---|
| A 源码 Desktop | 标准环境、Qt offscreen；原六页、七页、C.1/C.2A、88 项 Desktop 与安全回归 | 精确 SHA、依赖、结果和 SAFE_CI 0；不训练/Provider/私有数据 | 有前次 CI 证据；本轮未重跑 |
| B PyInstaller onedir | 受控 Windows x64 专用 venv；新隔离目录；不调用 ISCC | 真实构建、完整 TOC/DLL/许可证/哈希、排除项、实际包体积；不可借外部 DLL | 未执行 |
| C 真实冻结 exe | B 的 exe，隔离 profile、清理 PATH、网络受控；独立合成端到端 | sys.frozen、加载路径、C.1 保存→显式 C.2A→图/残差/QC→双报告，退出码和内容验收 | 未执行；原 smoke 没有这条路径 |
| D Inno 安装 | 同一 B 目录生成候选 Setup；普通用户安装/启动/重装/卸载 | 快捷方式、文件哈希、已安装 exe 再执行 C；保留配置/外部数据库/报告；失败诊断 | 新功能未执行；现有脚本仅当前主机范围 |
| E 干净 Windows | 无 Python/Conda/VS/项目目录的 Win10/Win11 x64 正式快照，普通用户人工点击 | 每个目标 OS 的实际 GUI、安装/卸载录像或截图、数字结果/报告/退出、安全记录 | 未执行；需准备有合法授权的干净系统 |

Hosted Windows Server 2022、开发机、Windows Sandbox 和完整 OS VM 分开记录。
Server 的 B/C/D 即使全部通过，也不自动满足 E；Win10/Win11 也不能互相替代。

### 6.1 真实冻结端到端的合成输入设计

未来可以在现有显式安装验收开关下添加受控 C.2A 子场景，或新增专用维护者入口，
均不得默认启动。夹具须由包内专用合成生成器构造，不能 import tests/、依赖 pytest
或访问 dist 下独立审核脚本。不把合成 SQLite 原件随安装器分发。

固定 S=[2,5,10,20,40,80,160] uM，Km=20 uM、Vmax=5 uM/min；
理论速率由独立公式 v=5*S/(20+S) 计算。
每曲线 t=[0,0.01,0.02,0.03,0.04] min；固定标定 signal=5+2*product，
原始合成 signal=5+2*v*t；显式声明无额外抽样误差，不代表真实测量误差为零。
保存标定来源、批次/条件、时间窗口、来源字节和 SHA256。
使用单一合成变体/样品/生物单位/批次，曲线技术身份明确，不能把 7 个底物浓度当作
7 个独立生物重复。所有记录带 SYNTHETIC 标识，只在私有临时目录中生成和清理。

通过现有导入、C.1 配置/计算/保存 API 产生 7 个已保存 analysis_id；
再通过第七页明确选择、只读核验、标记合成审核人员/UTC/理由后执行 C.2A。
不要另写拟合公式或静默强设状态；C.1 NOT_ESTABLISHED 必须保持。
Km/Vmax 恢复采用已有 Desktop 合成案例的 rel=1e-8 数值要求，不因冻结差异放宽。
图表、预测和残差逐条与原内核一致；残差定义为观察减拟合。
参数区间未计算，不运行 C.2B-1/MC/kcat/WT 比较。

### 6.2 正负场景与拒绝门槛

- 原六个抗体页面和第七页正常打开、滚动、切换、退出；不强制提前加载数值依赖。
- C.1 原件/派生记录不可覆盖，C.2A 不写回 SQLite；源库与已有边车前后摘要一致。
- 同会话导入→C.1 保存→选择多记录→审核→拟合→导出通过；来源变化后审核/结果失效。
- 普通 v3 回滚库成功；已有/后发 WAL/SHM/journal、篡改或混合条件 fail closed；
  不删除边车、不做自动 checkpoint、不迁移 schema。
- 拟合数值、单位、QC、依赖/算法版本与源摘要可复核；不能人工确认绕过资格。
- HTML 含图/残差/QC/限制且正确转义；JSON allow_nan=False；两者来源绑定；
  无效结果禁止导出，权限错误可重选路径，已有报告不覆盖，取消无副作用。
- 独立复制出的故障注入 bundle 缺少 SciPy OpenBLAS DLL 时，报告阶段/原因，
  C.2A 禁用且无伪造结果；六页、数据管理/C.1 仍可用。不得改真实安装或全局运行库。
- 在无系统 Python/Conda 的环境运行，记录实际加载的 SciPy/NumPy/BLAS/Qt DLL 路径；
  外部模块、缺失模块或错误位数一律不算验收成功。
- socket/DNS 守卫和调用计数验证无外网/Provider；检测无模型加载、无 ML 训练。
  执行 Michaelis–Menten 数值拟合不等于训练 AI 模型。
- 包内容审计拒绝真实数据库、WAL/SHM/journal、原始实验文件、私人序列、Key/.env、
  模型权重、开发缓存和非白名单 CSV；应用 `.pyd` 扩展不能被误当模型二进制删除。
- 缺依赖旧构建的说明仍清楚；旧构建不标记支持 C.2A，不覆盖历史构建来伪造结果。
- 七页/UI 截图和卸载前后文件清单、notices、源码附件对应关系、构建及制品 SHA256 留证。

图形验收不采用像素逆变换 abs=1e-25 作为浮点正确性标准。
保留原独立审核 33 passed/1 failed 与 Decimal 前向参考证据；冻结图表复核须沿用
已有明确的前向舍入界限及原生科学结果比较，不降低 Km/Vmax 的断言。

## 7. 下一阶段拟修改的精确范围（本轮均不执行）

| 文件/范围 | 最小拟改动 | 前置要求 |
|---|---|---|
| packaging/windows/requirements-build.txt，必要时新建 Windows 构建锁 | 固定 SciPy 1.18.1/hooks 2026.10 和传递依赖，保留已有直接版本；固定 wheel 哈希 | 逐包审阅；不在全局/Anaconda 装包；不把源码主依赖锁成仅 Python3.14 |
| packaging/windows/workbench.spec | 有条件移除 scipy 排除、补 SciPy metadata；优先标准 hooks，证实缺失才补最小收集 | 不动其他大型模块排除；审查 TOC 和实际 exe，不能只移一项就宣称成功 |
| tools/build_windows.py | 增加候选依赖/原生清单/源哈希及冻结验收元数据；确保新增审查资料进入允许的 docs 清单 | 继续源码/模板白名单；不得卷入脏 CLI、数据或任意 site-packages |
| desktop/installation_smoke.py 或新增 desktop/protein_c2a_smoke.py | 显式、合成、离线的真实冻结 C.2A 路径；strict JSON 状态和结果证据 | 不 import tests/或 dist；若新增子模块，确认自动白名单和 hook 纳入 |
| desktop/protein_mm.py（仅确有诊断缺口时） | 限定依赖/冻结诊断与安全错误信息，不改数值 API | 先证明具体缺口；不可变更科学算法、审核/来源合同 |
| tools/test_windows_installer.ps1 | 已安装 exe 的 C.2A 同场景、重装/卸载和数据保留证据 | 保护已有产品安装；仅新隔离目录；单独批准安装测试 |
| .github/workflows/windows-installer.yml | A/B/C/D 分离、冻结 C.2A 合成验收和报告；有权利证据才允许二进制上传 | 仍仅手动，不触发 Release；不修改 ci.yml 的 SAFE_CI/opt-in 边界 |
| docs/WINDOWS_THIRD_PARTY_AUDIT.md；packaging/windows/licenses 的明确新增材料/索引 | 补 SciPy 和实际 BLAS/LAPACK/GCC/运行库来源与义务，精确对应最终包 | MSVC 权利关闭前不得标全部通过；不伪造授权 |
| tools/collect_native_notices.py（仅格式确需扩展时） | 只为已核准格式增加安全解析 | 当前 tar/text 不是 wheel 解析器；先设计和测试；不是首轮必改 |
| docs/WINDOWS_DELIVERY_ACCEPTANCE.md、INSTALL_WINDOWS.md 与专项测试 | 更新 A–E、OS 范围、缺依赖/冻结状态；新增打包和冻结边界合成测试 | 不把计划写成完成；版本/发布状态另行批准 |
| packaging/windows/installer.iss（条件项） | 审查最低受支持 Win10 构建/架构，不加无必要的 SciPy 专属复制或自动安装运行库 | 最终支持矩阵批准；不更换 AppId 或误承诺 ARM64 |

不修改 pyproject 的产品版本 4.1.0rc2、任何科学算法、SQLite v3、冻结 ML 和验证结果。
不创建标签或覆盖历史 Release/安装包。本表不授权现在执行任一改动。

## 8. 风险、阻断与最小任务顺序

| 编号 | 等级与门槛 | 当前未关闭事项 |
|---|---|---|
| B01 | 发布阻断 | MSVC 再分发权利没有适用证据，不能由 workflow 输入关闭 |
| B02 | 发布阻断 | SciPy wheel 原生/静态组件、通知及许可例外尚未纳入最终分发审核 |
| B03 | 构建门槛 | 缺 SciPy/完整 hooks 锁，spec 排除仍在；当前目录缺 PyInstaller；无含 SciPy 的 onedir |
| B04 | 科研功能门槛 | 未从真实冻结 exe 走 C.1→C.2A→图表/双报告；源码 CI 不替代 |
| B05 | 来源/安全门槛 | 最终闭包的 DLL 加载来源、无私有数据/凭据、离线和缺 DLL 降级未实测 |
| B06 | 安装门槛 | 新数值包安装/启动/重装/卸载/保留策略未实测 |
| B07 | 正式发布门槛 | 干净 Win10/Win11 x64 人工验收、OS 构建范围和性能数据缺失 |
| B08 | 发布审批门槛 | 最终制品哈希/签名状态/扫描/版本、对应源码义务和独立发布授权未完成 |

体积、首次 SciPy 导入、双 BLAS 线程/CPU 指令选择和防病毒冷扫描是工程风险；
复杂 hooks 或运行库解析造成的缺 DLL 是 B/C 的实际失败条件，不靠源码环境成功豁免。
最终许可和安装验收未完成前，保持 WINDOWS_FROZEN_READINESS=NOT_READY。

最小后续实施拆分：

1. 单独审核候选版本/完整哈希锁及 SciPy notices；并行收集 MSVC 权利证据。
2. 获得下一轮授权后，仅做 spec/依赖/诊断和合成 smoke 的最小改动；执行 A，
   再在新私有目录尝试 B，不调用 ISCC、不上传二进制。失败先定位，不改科学阈值。
3. B 通过后执行真实 exe 的 C 及缺依赖反例，记录数值、来源、安全与性能；
   进行独立代码/许可复核。这里仍不得把安装或公开分发标记完成。
4. 许可与分发权门槛关闭、获得单独授权后，才执行候选 Inno D；
   仍不创建正式 Release。准备合法干净 Win10/Win11 环境执行 E。
5. 全部证据完成后，另行审核选择性提交、CI 和发布授权；不自动沿用本轮授权。

本轮验证仅为：Git 基线/索引核对、只读源码审查、官方文本/包元数据查询、
现有包 LICENSE/文件大小/SHA256/PE 普通导入表检查，以及新增文档格式/保护核对。
没有重跑模型/源码测试，没有训练、Provider、真实实验输入或密封历史评价。
没有安装、构建、安装器运行、上传、提交、推送、tag 或 Release。
完成 D2 设计审查后停止。
