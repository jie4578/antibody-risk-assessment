@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0" || exit /b 1
set "KMP_DUPLICATE_LIB_OK=TRUE"

echo ============================================================
echo   BioResearch Workbench v5.0.0 - 一键安装与启动
echo   抗体可开发性与蛋白质工程本地科研工作台
echo ============================================================
echo.

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -E -s -c "import desktop.main, scipy, pandas, openpyxl, docx" >nul 2>nul
    if not errorlevel 1 (
        echo [OK] 检测到本地环境已就绪，正在启动桌面工作台...
        goto :launch
    )
)

echo [1/3] 正在检测本机 Python 环境（需要 Python 3.10 及以上）...
set "PY_CMD="
for %%C in ("py -3.12" "py -3.11" "py -3.10" "py -3" "python") do (
    if not defined PY_CMD (
        %%~C -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
        if not errorlevel 1 set "PY_CMD=%%~C"
    )
)

if not defined PY_CMD (
    echo.
    echo [未检测到 Python 3.10+] 请先完成一次 Python 安装：
    echo   1. 打开 https://www.python.org/downloads/ 下载 Windows 版 Python（推荐 3.12）
    echo   2. 安装界面最下方务必勾选 "Add python.exe to PATH"
    echo   3. 安装完成后，重新双击本文件即可自动完成配置并启动
    echo.
    pause
    exit /b 1
)

echo [OK] 已找到可用 Python：%PY_CMD%

if not exist ".venv\Scripts\python.exe" (
    echo [2/3] 正在当前目录创建独立虚拟环境 .venv（不会污染系统环境）...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [错误] 虚拟环境创建失败，请检查目录写入权限。
        pause
        exit /b 1
    )
)

echo [3/3] 首次启动正在安装桌面端依赖（约 1-3 分钟，之后启动仅需 1 秒）...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check ".[desktop]"
if errorlevel 1 (
    echo.
    echo [提示] 默认源安装较慢或受限，正在自动切换清华 PyPI 镜像重试...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -i https://pypi.tuna.tsinghua.edu.cn/simple ".[desktop]"
    if errorlevel 1 (
        echo.
        echo [错误] 依赖安装未完成，请检查网络连接后重新双击本文件。
        pause
        exit /b 1
    )
)

:launch
if /i "%~1"=="--check" (
    echo [CHECK] 环境检查通过，跳过弹出图形窗口。
    exit /b 0
)

echo.
echo 正在打开 BioResearch Workbench...
echo （提示：如需启用本地 ESM2-150M 突变扫描，可在终端执行 .\.venv\Scripts\python.exe -m pip install ".[desktop,dl]"）
".venv\Scripts\python.exe" -E -s -X utf8 -m desktop.main
if errorlevel 1 (
    echo.
    echo [错误] 工作台未能正常启动，请查看上方报错信息。
    pause
    exit /b 1
)
exit /b 0
