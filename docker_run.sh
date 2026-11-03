#!/usr/bin/env bash
# ==============================================================================
# Helper Script to Run RISCV-Secure-MAC in Docker (Linux / macOS / WSL)
# ==============================================================================
set -e

ACTION="${1:-test}"

echo "======================================================================"
echo "  RISCV-Secure-MAC Docker Environment Controller"
echo "  Target Action: ${ACTION}"
echo "======================================================================"

case "${ACTION}" in
    build)
        echo "--> Building Docker Image: riscv-secure-mac:latest..."
        docker compose build
        ;;
    test)
        echo "--> Running All 18 Master Verification Suites..."
        docker compose run --rm test
        ;;
    linter)
        echo "--> Running PySlang RTL Linter across 38 files..."
        docker compose run --rm linter
        ;;
    benchmarks)
        echo "--> Running RISC-V ACT & Embench-IoT Benchmarks..."
        docker compose run --rm benchmarks
        ;;
    faults)
        echo "--> Running Statistical Fault Campaign (4,400 Trials)..."
        docker compose run --rm fault-campaign
        ;;
    paper)
        echo "--> Compiling All LaTeX Manuscripts inside Docker..."
        docker compose run --rm paper
        ;;
    dev|shell|bash)
        echo "--> Launching Interactive Development Shell..."
        docker compose run --rm dev
        ;;
    help|*)
        echo "Usage: ./docker_run.sh [build | test | linter | benchmarks | faults | paper | dev]"
        echo ""
        echo "Commands:"
        echo "  build       Build the Docker image locally"
        echo "  test        Run all 18 verification suites (Default)"
        echo "  linter      Run PySlang RTL syntax and elaboration checks"
        echo "  benchmarks  Run RISC-V ACT & Embench-IoT benchmarks"
        echo "  faults      Run statistical fault injection campaign"
        echo "  paper       Compile LaTeX manuscripts (main_onecolumn, main_8pages, main)"
        echo "  dev         Open interactive bash shell with workspace mounted"
        ;;
esac
