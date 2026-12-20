/* File: sw/src/crt0.S
 * Bare-metal RV32I reset trampoline and C startup for top_module_axi.
 */

    .section .text.boot, "ax"
    .globl _boot
_boot:
    lui  t0, %hi(_start)
    addi t0, t0, %lo(_start)
    jalr x0, t0, 0

    .section .text.startup, "ax"
    .globl _start
_start:
    lui  sp, 0x00001
    addi sp, sp, -4

    /* Clear .bss with 32-bit word stores only (RV32I lw/sw core). */
    la   t0, __bss_start
    la   t1, __bss_end
bss_clear_loop:
    bgeu t0, t1, bss_clear_done
    sw   zero, 0(t0)
    addi t0, t0, 4
    jal  zero, bss_clear_loop
bss_clear_done:
    jal  ra, main
halt_loop:
    jal  zero, halt_loop
