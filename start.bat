@echo off
REM 期货/证券处罚监测平台 —— 本地启动脚本
REM 双击运行，浏览器打开 http://localhost:8001
setlocal
cd /d "%~dp0"
set PY=C:\Users\Administrator\.workbuddy\binaries\python\envs\default\Scripts\python.exe
if not exist "%PY%" set PY=python

echo [启动] 期货/证券处罚监测平台  http://localhost:8001
echo [提示] 关闭窗口即停止服务
echo.
start "" http://localhost:8001
"%PY%" app\server.py
endlocal
