@echo off
chcp 65001 >nul
title 穗谷镇 · Sprout Valley
cd /d "%~dp0"

echo.
echo   ============================================
echo    穗 谷 镇   SPROUT VALLEY
echo    正在启动游戏...
echo   ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo   [错误] 未找到 Python。
    echo   请先安装 Python 3.10+ 并勾选 "Add to PATH"。
    echo   下载地址: https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

python -c "import pygame" >nul 2>nul
if errorlevel 1 (
    echo   [提示] 首次运行，正在安装依赖 pygame...
    python -m pip install -r requirements.txt
    echo.
)

python main.py %*

if errorlevel 1 (
    echo.
    echo   [提示] 游戏异常退出，错误信息如上。
    pause
)
