@echo off
REM Task entry wrapper - cleans duplicate env vars before launching Python.
REM
REM Why: this machine has BOTH HTTPS_PROXY and https_proxy (case-duplicate).
REM       Windows CreateProcess fails on case-insensitive duplicate env keys,
REM       which killed the scheduled task with 0xC000013A.
REM       cmd.exe rebuilds the environment block, which avoids the issue.
REM
REM Usage: run_task.bat <script.py> [args...]

setlocal
cd /d "%~dp0"

REM Drop lowercase proxy variants (keep uppercase) to avoid duplicate keys
set "https_proxy="
set "http_proxy="
set "all_proxy="

set "GIT_TERMINAL_PROMPT=0"
set "GCM_INTERACTIVE=never"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"

set "PY=C://Users//Administrator//.workbuddy//binaries//python//envs//default//Scripts//python.exe"
set "RUNNER=%~dp0app\task_runner.py"

if "%~1"=="" goto usage
"%PY%" "%RUNNER%" %*
exit /b %ERRORLEVEL%

:usage
echo Usage: run_task.bat ^<script.py^> [args...]
exit /b 1
