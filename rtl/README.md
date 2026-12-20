# RTL Directory Guide (`riscv-secure-aes`)

## Compilation & Simulation Notes
- **SystemVerilog Mode Required:** All `.sv` and `.v` modules under `rtl/` (`top_module_axi.v`, `cpu_to_axi_master.v`, `axi_interconnect_1m2s.v`, `dmem_axi.v`, `riscv_cpu.sv`, `aes256_axi.sv`, `aes256_core.sv`, `rst_glitch_filter.sv`) use SystemVerilog constructs and must be compiled in SystemVerilog mode:
  - **Verilator:** `verilator --lint-only -Wall -DSYNTHESIS -GCFG_MODE=1 -f rtl/filelists/synth.f --top-module top_module_axi`
  - **Icarus Verilog:** `iverilog -g2012`
  - **Vivado:** `read_verilog -sv` (define `SYNTHESIS` for synthesis)

## Directory Layout & Filelists
- `rtl/top/top_module_axi.v`: SoC top-level integrating `rst_glitch_filter`, `riscv_cpu`, `cpu_to_axi_master`, `axi_interconnect_1m2s`, `dmem_axi`, and `aes256_axi`.
- `rtl/aes/`: NIST FIPS 197 AES-256 accelerator (`aes256_sbox.sv`, `aes256_mixcolumns.sv`, `aes256_keysched.sv`, `aes256_core.sv`, `aes256_axi.sv`).
- `rtl/bus/`: Registered AMBA AXI4-Lite master bridge (`cpu_to_axi_master.v`), 1M2S crossbar (`axi_interconnect_1m2s.v`), and `*_sva.sv` checkers.
- `rtl/cpu/`: Pure RV32I 5-stage core (`riscv_cpu.sv`), `dmem_axi.v`, `dmem.sv`, `imem.sv`, `regfile.sv`, and pipeline/hazard units.
- `rtl/security/`: Reset glitch filter (`rst_glitch_filter.sv`).
- `rtl/filelists/synth.f`: Synthesizable RTL files (excludes `*_sva.sv`).
- `rtl/filelists/sim.f`: Simulation RTL files (includes `*_sva.sv`, guarded by `` `ifndef SYNTHESIS ``).
