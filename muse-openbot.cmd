@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "ROOT=%~dp0"
if not defined MUSE_OPENBOT_HOME set "MUSE_OPENBOT_HOME=%LOCALAPPDATA%\MuseOpenBot"
set "PY=%MUSE_OPENBOT_HOME%\venv\Scripts\python.exe"
if "%~1"=="" goto usage
if /I "%~1"=="help" goto usage
if /I "%~1"=="--help" goto usage
if /I "%~1"=="setup" goto setup
if not exist "%PY%" (
  echo Run .\muse-openbot.cmd setup first.
  exit /b 1
)
cd /d "%MUSE_OPENBOT_HOME%" || exit /b 1
"%PY%" -I -B -X utf8 "%ROOT%bridge.py" %*
exit /b %errorlevel%
:setup
where uv >nul 2>&1 || (echo Install uv first. See docs\windows.md. & exit /b 1)
where opencode >nul 2>&1 || (echo Install the OpenCode CLI first. & exit /b 1)
if not exist "%PY%" (
  uv venv --python 3.12 "%MUSE_OPENBOT_HOME%\venv" || exit /b 1
)
uv pip install --python "%PY%" -r "%ROOT%requirements.txt" || exit /b 1
uv pip check --python "%PY%" || exit /b 1
echo Ready. Next: .\muse-openbot.cmd test
exit /b 0
:usage
echo Usage: .\muse-openbot.cmd setup ^| test ^| verify ^| browser-test ^| login ^| configure ^| on [--lan IP/prefix] ^| check ^| chat ^| off ^| snippet
