@echo off
REM ==============================================================================
REM Helper Script to Run RISCV-Secure-MAC in Docker (Windows CMD / PowerShell)
REM ==============================================================================

set ACTION=%1
if "%ACTION%"=="" set ACTION=test

echo ======================================================================
echo   RISCV-Secure-MAC Docker Environment Controller (Windows)
echo   Target Action: %ACTION%
echo ======================================================================

if "%ACTION%"=="build" (
    echo --^> Building Docker Image: riscv-secure-mac:latest...
    docker compose build
    goto end
)

if "%ACTION%"=="test" (
    echo --^> Running All 18 Master Verification Suites...
    docker compose run --rm test
    goto end
)

if "%ACTION%"=="linter" (
    echo --^> Running PySlang RTL Linter across 38 files...
    docker compose run --rm linter
    goto end
)

if "%ACTION%"=="benchmarks" (
    echo --^> Running RISC-V ACT and Embench-IoT Benchmarks...
    docker compose run --rm benchmarks
    goto end
)

if "%ACTION%"=="faults" (
    echo --^> Running Statistical Fault Campaign (4,400 Trials)...
    docker compose run --rm fault-campaign
    goto end
)

if "%ACTION%"=="paper" (
    echo --^> Compiling All LaTeX Manuscripts inside Docker...
    docker compose run --rm paper
    goto end
)

if "%ACTION%"=="dev" (
    echo --^> Launching Interactive Development Shell...
    docker compose run --rm dev
    goto end
)

if "%ACTION%"=="bash" (
    echo --^> Launching Interactive Development Shell...
    docker compose run --rm dev
    goto end
)

echo Usage: docker_run.bat [build ^| test ^| linter ^| benchmarks ^| faults ^| paper ^| dev]
echo.
echo Commands:
echo   build       Build the Docker image locally
echo   test        Run all 18 verification suites (Default)
echo   linter      Run PySlang RTL syntax and elaboration checks
echo   benchmarks  Run RISC-V ACT and Embench-IoT benchmarks
echo   faults      Run statistical fault injection campaign
echo   paper       Compile LaTeX manuscripts (main_onecolumn, main_8pages, main)
echo   dev         Open interactive bash shell with workspace mounted

:end
