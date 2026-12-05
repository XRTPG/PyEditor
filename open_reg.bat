@echo off
chcp 65001 >nul
setlocal

set "KEY=HKCU\Software\PyEditor\PyEditor"

reg query "%KEY%" >nul 2>&1
if errorlevel 1 (
    echo 未找到注册表项：%KEY%
    echo 请先运行一下程序后再打开。
    pause
    exit /b
)

:: 设置 regedit 的"上次打开位置"，启动后自动定位到该项
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Applets\Regedit" /v LastKey /t REG_SZ /d "计算机\HKEY_CURRENT_USER\Software\PyEditor\PyEditor" /f >nul

:: 如果 regedit 已经开着，先关掉，否则不会重新定位
taskkill /f /im regedit.exe >nul 2>&1

start "" regedit
exit /b