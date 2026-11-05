@echo off
setlocal
set "VERIBLE_BIN="

if exist "%~dp0verible\verible-verilog-lint.exe" (
    set "VERIBLE_BIN=%~dp0verible\verible-verilog-lint.exe"
) else (
    where verible-verilog-lint >nul 2>nul
    if %ERRORLEVEL% equ 0 (
        set "VERIBLE_BIN=verible-verilog-lint"
    )
)

if not defined VERIBLE_BIN (
    echo ==============================================================================
    echo [ERROR] Verible binary not found at %~dp0verible\verible-verilog-lint.exe
    echo         and 'verible-verilog-lint' is not found in system PATH.
    echo.
    echo Please install Verible, add it to PATH, or use PySlang linter:
    echo     python tools/linting/run_full_linter.py
    echo ==============================================================================
    exit /b 1
)

if "%~1"=="" (
    echo [ERROR] Usage: run_lint.bat ^<path_to_sv_file^>
    exit /b 1
)

echo [VERIBLE LINT] Checking: %~1
"%VERIBLE_BIN%" --rules_config_search %*
if %ERRORLEVEL% equ 0 (
    echo [VERIBLE LINT] PASSED: Clean SystemVerilog syntax and rules!
) else (
    echo [VERIBLE LINT] FAILED: Please review lint errors above.
    exit /b 1
)
endlocal
