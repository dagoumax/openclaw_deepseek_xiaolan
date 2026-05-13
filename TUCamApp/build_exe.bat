@echo off
chcp 65001 >nul
title TUCam App - 打包为 exe

echo ============================================
echo   打包为单文件 exe（使用 PyInstaller）
echo ============================================
echo.

REM ---- 1. 检查 PyInstaller ----
pip show pyinstaller >nul 2>&1
if %errorlevel% neq 0 (
    echo 📦 正在安装 PyInstaller...
    pip install pyinstaller
    if %errorlevel% neq 0 (
        echo ❌ PyInstaller 安装失败
        pause
        exit /b 1
    )
)
echo ✅ PyInstaller 已安装

REM ---- 2. 检查 TUCam.dll ----
echo.
echo 🔍 查找 TUCam.dll...
set DLL_SRC=
if exist "%windir%\system32\TUCam.dll" set DLL_SRC=%windir%\system32\TUCam.dll
if "%DLL_SRC%"=="" if defined TUCAM_SDK_DIR (
    if exist "%TUCAM_SDK_DIR%\sdk\lib\All_x64\TUCam.dll" set DLL_SRC=%TUCAM_SDK_DIR%\sdk\lib\All_x64\TUCam.dll
)
if "%DLL_SRC%"=="" if exist "C:\Program Files\TUCam_SDK\sdk\lib\All_x64\TUCam.dll" (
    set DLL_SRC=C:\Program Files\TUCam_SDK\sdk\lib\All_x64\TUCam.dll
)

REM ---- 3. 执行打包 ----
echo.
echo 🔨 正在打包...
pyinstaller ^
    --onefile ^
    --windowed ^
    --name "TUCamControl" ^
    --add-data "TUCam.py;." ^
    --add-data "camera_controller.py;." ^
    --hidden-import PyQt5.sip ^
    --hidden-import numpy.core._multiarray_umath ^
    --collect-all PyQt5 ^
    main.py

if %errorlevel% neq 0 (
    echo ❌ 打包失败
    pause
    exit /b 1
)

REM ---- 4. 拷贝 TUCam.dll 到输出目录 ----
if not "%DLL_SRC%"=="" (
    echo.
    echo 📦 正在拷贝 TUCam.dll 到输出目录...
    copy "%DLL_SRC%" "dist\TUCam.dll" >nul
    echo ✅ TUCam.dll 已打包
) else (
    echo ⚠️ 未找到 TUCam.dll
    echo    打包后的 exe 需要配合 TUCam.dll 使用
    echo    请将 TUCam.dll 放到 exe 同目录下或 C:\Windows\System32
)

echo.
echo ============================================
echo   🚀 打包完成！
echo.
echo   输出文件: dist\TUCamControl.exe
echo.
echo   在目标设备上只需拷贝：
echo     dist\TUCamControl.exe
echo     dist\TUCam.dll （如果未安装 SDK）
echo ============================================
pause
