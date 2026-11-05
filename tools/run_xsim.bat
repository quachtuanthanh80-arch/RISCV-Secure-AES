@echo off
setlocal enabledelayedexpansion
if not defined VIVADO_BIN (
    if exist "C:\AMDDesignTools\2026.1\Vivado\bin" (
        set "VIVADO_BIN=C:\AMDDesignTools\2026.1\Vivado\bin"
    ) else if exist "C:\Xilinx\Vivado\2024.1\bin" (
        set "VIVADO_BIN=C:\Xilinx\Vivado\2024.1\bin"
    ) else (
        set "VIVADO_BIN="
    )
)

if defined VIVADO_BIN (
    set "XVLOG=%VIVADO_BIN%\xvlog.bat"
    set "XELAB=%VIVADO_BIN%\xelab.bat"
    set "XSIM=%VIVADO_BIN%\xsim.bat"
) else (
    set "XVLOG=xvlog"
    set "XELAB=xelab"
    set "XSIM=xsim"
)

if "%~1"=="" (
    echo [ERROR] Usage: run_xsim.bat ^<top_module^> ^<source_files...^>
    exit /b 1
)

set TOP_MOD=%~1
set FILES=

shift
:loop
if "%~1"=="" goto endloop
set FILES=!FILES! "%~1"
shift
goto loop
:endloop

echo ========================================================
echo [XSIM RUNNER] 1. Compiling SystemVerilog files with xvlog...
echo ========================================================
call "%XVLOG%" -sv -nolog !FILES!
if !ERRORLEVEL! neq 0 (
    echo [ERROR] xvlog compilation failed.
    exit /b 1
)

echo ========================================================
echo [XSIM RUNNER] 2. Elaborating design snapshot with xelab...
echo ========================================================
call "%XELAB%" -debug typical -nolog !TOP_MOD! -s "!TOP_MOD!_sim"
if !ERRORLEVEL! neq 0 (
    echo [ERROR] xelab elaboration failed.
    exit /b 1
)

echo ========================================================
echo [XSIM RUNNER] 3. Running headless simulation with xsim...
echo ========================================================
if exist "!TOP_MOD!_sim.log" del /q "!TOP_MOD!_sim.log"
call "%XSIM%" "!TOP_MOD!_sim" -R -log "!TOP_MOD!_sim.log"
set XSIM_RET=!ERRORLEVEL!
if !XSIM_RET! neq 0 (
    echo [ERROR] xsim simulation failed with return code !XSIM_RET!.
    exit /b !XSIM_RET!
)

if exist "!TOP_MOD!_sim.log" (
    findstr /i /c:"Error:" /c:"FAIL" /c:"$error" "!TOP_MOD!_sim.log" > nul
    if !ERRORLEVEL! equ 0 (
        echo ========================================================
        echo [ERROR] Failure or assertion error detected in simulation log:
        echo ========================================================
        findstr /i /c:"Error:" /c:"FAIL" /c:"$error" "!TOP_MOD!_sim.log"
        exit /b 1
    )
)

echo ========================================================
echo [XSIM RUNNER] SUCCESS: All simulation tests finished!
echo ========================================================
endlocal
