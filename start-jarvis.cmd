@echo off
setlocal EnableExtensions DisableDelayedExpansion
title JARVIS

rem Double-click to run JARVIS, or use --setup-only to prepare it without starting.
set "JARVIS_LAUNCH_SETUP_ONLY=0"
set "JARVIS_LAUNCH_EXIT=0"
set "JARVIS_LAUNCH_PUSHED=0"
set "JARVIS_LAUNCH_PYTHON="

if /I "%~1"=="--setup-only" set "JARVIS_LAUNCH_SETUP_ONLY=1"
if not "%~1"=="" if /I not "%~1"=="--setup-only" goto usage
if not "%~2"=="" goto usage

rem Use this file's folder, including when its path contains spaces.
rem PUSHD also supports a project stored on a Windows network share.
pushd "%~dp0" >nul 2>&1
if errorlevel 1 goto folder_error
set "JARVIS_LAUNCH_PUSHED=1"

echo.
echo  JARVIS - Your personal AI workspace
echo.
if not exist "app.py" goto files_error
if not exist "requirements.txt" goto files_error

if exist ".venv\Scripts\python.exe" goto check_environment

rem Look for an installed Python interpreter. Nothing is downloaded here.
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 set "JARVIS_LAUNCH_PYTHON=py -3"
if defined JARVIS_LAUNCH_PYTHON goto create_environment

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 set "JARVIS_LAUNCH_PYTHON=python"
if defined JARVIS_LAUNCH_PYTHON goto create_environment

python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 set "JARVIS_LAUNCH_PYTHON=python3"
if defined JARVIS_LAUNCH_PYTHON goto create_environment
goto python_error

:create_environment
echo Creating the local Python environment...
%JARVIS_LAUNCH_PYTHON% -m venv ".venv"
if errorlevel 1 goto environment_error
goto check_dependencies

:check_environment
echo Using the existing local Python environment.
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if errorlevel 1 goto existing_environment_error

:check_dependencies
if not exist ".venv\jarvis-requirements.installed.txt" goto install_dependencies
fc /b "requirements.txt" ".venv\jarvis-requirements.installed.txt" >nul 2>&1
if errorlevel 1 goto install_dependencies
echo Dependencies are already up to date.
goto ready

:install_dependencies
echo Installing the packages listed in requirements.txt...
echo The first setup needs an internet connection.
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "requirements.txt"
if errorlevel 1 goto dependencies_error

rem Record the exact requirements only after pip finishes successfully.
copy /y "requirements.txt" ".venv\jarvis-requirements.installed.txt" >nul
if errorlevel 1 goto marker_error

:ready
if "%JARVIS_LAUNCH_SETUP_ONLY%"=="1" goto setup_complete

rem This launcher always serves JARVIS on this computer only.
rem PORT may still be customized in the environment or the local .env file.
set "JARVIS_HOST=127.0.0.1"
echo.
".venv\Scripts\python.exe" -c "import os; from dotenv import load_dotenv; load_dotenv('.env'); port = int(os.getenv('PORT', '5000')); assert 1 <= port <= 65535, 'PORT must be between 1 and 65535'; print('Open JARVIS in your browser: http://127.0.0.1:' + str(port))"
if errorlevel 1 goto configuration_error
echo Keep this window open while using JARVIS. Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" "app.py"
set "JARVIS_LAUNCH_EXIT=%ERRORLEVEL%"
echo.
if "%JARVIS_LAUNCH_EXIT%"=="0" echo JARVIS has stopped.
if not "%JARVIS_LAUNCH_EXIT%"=="0" echo JARVIS stopped with an error. See the details above.
goto finish

:setup_complete
echo.
echo Setup complete. Run start-jarvis.cmd to open JARVIS.
goto finish

:usage
echo Usage: start-jarvis.cmd [--setup-only]
echo   --setup-only prepares Python packages without running JARVIS.
set "JARVIS_LAUNCH_SETUP_ONLY=1"
set "JARVIS_LAUNCH_EXIT=2"
goto finish

:folder_error
echo Could not open the JARVIS folder. Move the project to a folder you can access.
set "JARVIS_LAUNCH_EXIT=1"
goto finish

:files_error
echo app.py or requirements.txt is missing.
echo Extract the complete project folder before running this launcher.
set "JARVIS_LAUNCH_EXIT=1"
goto finish

:python_error
echo Python 3.11 or newer was not found.
echo Install Python from https://www.python.org/downloads/windows/
echo Enable the Python launcher or Add Python to PATH during installation.
echo Then close this window and run start-jarvis.cmd again.
set "JARVIS_LAUNCH_EXIT=1"
goto finish

:environment_error
echo.
echo The local Python environment could not be created.
echo Check the error above and make sure this project folder is writable.
set "JARVIS_LAUNCH_EXIT=1"
goto finish

:existing_environment_error
echo.
echo The existing .venv is unavailable or uses a Python version older than 3.11.
echo Rename the .venv folder, then run this launcher again to create a new one.
echo Your conversations and project files do not need to be removed.
set "JARVIS_LAUNCH_EXIT=1"
goto finish

:dependencies_error
echo.
echo Package installation did not complete. See the pip error above.
echo Check your internet connection and run the launcher again to retry.
set "JARVIS_LAUNCH_EXIT=1"
goto finish

:marker_error
echo.
echo Packages were installed, but the setup marker could not be saved.
echo Check that the .venv folder is writable, then run the launcher again.
set "JARVIS_LAUNCH_EXIT=1"
goto finish

:configuration_error
echo.
echo Check PORT in your environment or .env file. Use a number such as 5000.
set "JARVIS_LAUNCH_EXIT=1"
goto finish

:finish
if "%JARVIS_LAUNCH_PUSHED%"=="1" popd
if not "%JARVIS_LAUNCH_SETUP_ONLY%"=="1" pause
exit /b %JARVIS_LAUNCH_EXIT%
