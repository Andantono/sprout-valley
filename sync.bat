@echo off
chcp 65001 >nul
title 同步 · 穗谷镇 Sprout Valley Sync
cd /d "%~dp0"

echo.
echo   ============================================
echo    同步到 GitHub   Sync to GitHub
echo    本地修改 -^> 提交 -^> 推送到云端仓库
echo   ============================================
echo.

where git >nul 2>nul
if errorlevel 1 (
    echo   [错误] 未找到 Git，请先安装。
    pause
    exit /b 1
)

REM --- 取用凭据 ---
REM 令牌优先从用户环境变量 GITHUB_TOKEN 读取；
REM 若未设置，则使用 git 的 credential store（已在本机配置）。
if defined GITHUB_TOKEN (
    set "GIT_ASKPASS=%TEMP%\sv_askpass.bat"
    > "%GIT_ASKPASS%" echo @echo off
    >> "%GIT_ASKPASS%" echo echo %%GITHUB_TOKEN%%
    set "GIT_TERMINAL_PROMPT=0"
)

REM --- 拉取云端最新改动 ---
echo   [1/4] 拉取云端最新版本...
git pull --rebase --autostash origin main
if errorlevel 1 (
    echo.
    echo         拉取失败。若提示认证错误，请设置 GITHUB_TOKEN 环境变量。
    goto :finish
)

REM --- 暂存改动 ---
echo.
echo   [2/4] 暂存本地改动...
git add -A

REM --- 有改动则提交 ---
git diff --cached --quiet
if errorlevel 1 (
    echo.
    set /p COMMIT_MSG=   请输入本次改动说明（直接回车使用默认）:
    if "%COMMIT_MSG%"=="" (
        git commit -m "chore: 更新穗谷镇内容"
    ) else (
        git commit -m "%COMMIT_MSG%"
    )
    echo   [3/4] 提交完成
) else (
    echo   [3/4] 本地没有新改动，跳过提交
)

REM --- 推送 ---
echo.
echo   [4/4] 推送到 GitHub...
git push origin main
if errorlevel 1 (
    echo.
    echo         推送失败。请检查网络或凭据设置。
    goto :finish
)

if defined GIT_ASKPASS del "%GIT_ASKPASS%" >nul 2>nul

echo.
echo   ============================================
echo    同步完成！云端仓库已更新。
echo    仓库地址: https://github.com/Andantono/sprout-valley
echo   ============================================
goto :finish

:finish
echo.
pause
