@echo off
chcp 65001 >nul
title TUCam App 安装程序

echo ============================================
echo   TUCam Camera Control - 环境配置
echo ============================================
echo.

REM ---- 1. 检查 Python ----
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ 未检测到 Python，请先安装 Python 3.8+
    echo    下载: https://www.python.org/downloads/
    pause
    exit /b 1
)
echo ✅ Python 已安装

REM ---- 2. 安装 Python 依赖 ----
echo.
echo 📦 正在安装 Python 依赖...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo ⚠️ pip 安装出错，可手动执行: pip install -r requirements.txt
    pause
    exit /b 1
)
echo ✅ Python 依赖安装完成

REM ---- 3. 检查 TUCam.dll ----
echo.
echo 🔍 检查 TUCam SDK...
set FOUND_DLL=0

REM 检查 System32
if exist %windir%\system32\TUCam.dll set FOUND_DLL=1

REM 检查环境变量 TUCAM_SDK_DIR
if defined TUCAM_SDK_DIR (
    if exist "%TUCAM_SDK_DIR%\sdk\lib\All_x64\TUCam.dll" set FOUND_DLL=1
)

REM 检查默认路径
if exist "C:\Program Files\TUCam_SDK\sdk\lib\All_x64\TUCam.dll" set FOUND_DLL=1
if exist "C:\Program Files\Tucam Camera Driver\sdk\lib\All_x64\TUCam.dll" set FOUND_DLL=1

if %FOUND_DLL% equ 1 (
    echo ✅ TUCam.dll 已找到
) else (
    echo ⚠️ 未找到 TUCam.dll
    echo    请安装 TUCam SDK 或拷贝 TUCam.dll 到以下目录之一：
    echo      - C:\Windows\System32\
    echo      - 本文件夹
    echo.
    echo    设置环境变量 TUCAM_SDK_DIR 指向 SDK 目录也可。
    echo    或用 simple mode 运行模拟预览（不连相机）
)

REM ---- 4. 完成 ----
echo.
echo ============================================
echo   🚀 安装完成！
echo.
echo   运行方式:
echo     cd TUCamApp
echo     python main.py
echo.
echo   如需打包成 exe，运行:
echo     build_exe.bat
echo ============================================
pause
