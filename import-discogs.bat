@echo off
rem Import the Discogs catalogue into a local database. Double-click to run.
rem With no arguments it uses the defaults: data\discogs and data\discogs\discogs.sqlite.
rem Optional overrides (from a Command Prompt): --dump-dir DIR  --output FILE
setlocal EnableExtensions
pushd "%~dp0" || goto :cd_failed

set "PAUSE_ON_EXIT=0"
if "%~1"=="" set "PAUSE_ON_EXIT=1"

set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>&1
if errorlevel 1 goto :no_uv
if not exist ".venv\" goto :no_venv

echo Importing the Discogs catalogue. This can take a while.
echo.
uv run --no-sync python -m scripts.import_discogs %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo The Discogs import stopped with an error ^(see above^).
)
goto :finish

:no_uv
echo The 'uv' tool is not installed yet. Install uv (https://docs.astral.sh/uv/) and try again.
set "EXIT_CODE=1"
goto :finish

:no_venv
echo Setup has not been run yet. Run "uv sync" in this folder first.
set "EXIT_CODE=1"
goto :finish

:cd_failed
echo Could not open the folder containing this file.
set "EXIT_CODE=1"
set "PAUSE_ON_EXIT=1"
goto :finish

:finish
popd 2>nul
if "%PAUSE_ON_EXIT%"=="1" (
    echo.
    pause
)
endlocal & exit /b %EXIT_CODE%
