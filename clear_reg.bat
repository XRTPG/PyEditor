@echo off
chcp 65001 >nul
setlocal

set "KEY=HKCU\Software\PyEditor\PyEditor"
set "PARENT=HKCU\Software\PyEditor"

reg query "%KEY%" >nul 2>&1
if errorlevel 1 (
    echo 未发现注册表残留，无需清理。
    pause
    exit /b
)

echo 将删除以下注册表项（包含全部设置、播放列表等）：
echo   %PARENT%
echo.
set /p CONFIRM=确认删除请输入 Y 后回车：
if /i not "%CONFIRM%"=="Y" (
    echo 已取消。
    pause
    exit /b
)

reg delete "%PARENT%" /f >nul 2>&1
if errorlevel 1 (
    echo 删除失败，请确认程序已关闭后重试。
) else (
    echo 已清理完成。
)
pause