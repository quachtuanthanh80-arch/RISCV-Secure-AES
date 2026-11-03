# ==============================================================================
# RISC-V RV32I Assembly Program: Machine-Mode Trap Vector & Fault ISR
#
# Hardware Target: RV32I Core with Machine-Mode CSRs (mstatus, mie, mtvec, mepc, mcause, mip)
# Functionality:
# 1. Configures CSR_MTVEC (0x305) to point to the trap entry handler.
# 2. Enables Machine External Interrupts (MEIE, bit 11 in CSR_MIE, 0x304).
# 3. Enables Global Machine Interrupts (MIE, bit 3 in CSR_MSTATUS, 0x300).
# 4. Provides trap_entry ISR that:
#    - Saves context (caller-saved registers)
#    - Identifies interrupt cause from CSR_MCAUSE (0x8000000B = Machine External Interrupt)
#    - Services Secure MAC accelerator fault IRQ by writing 1 to MAC_STATUS_REG[0] (W1C)
#    - Increments the fault recovery telemetry counter
#    - Restores context
#    - Returns safely via mret to the interrupted program in CSR_MEPC
# ==============================================================================

.section .text
.globl trap_init
.globl trap_entry
.globl get_trap_fault_count
.globl clear_trap_fault_count

# ------------------------------------------------------------------------------
# trap_init:
# Initializes Machine-Mode Trap Vector and enables hardware interrupt handling.
# C Prototype: void trap_init(void);
# ------------------------------------------------------------------------------
trap_init:
    # 1. Set mtvec to address of trap_entry (Direct Mode)
    la      t0, trap_entry
    csrw    mtvec, t0

    # 2. Enable Machine External Interrupts (MEIE: bit 11 of mie)
    li      t1, 0x800           # (1 << 11) = 0x800
    csrs    mie, t1

    # 3. Enable Global Interrupts (MIE: bit 3 of mstatus)
    li      t2, 0x008           # (1 << 3)  = 0x008
    csrs    mstatus, t2

    ret

# ------------------------------------------------------------------------------
# trap_entry:
# Main trap vector entered upon synchronous exceptions or asynchronous IRQs.
# Hardware auto-sets:
#   mepc    <= interrupted PC
#   mcause  <= trap cause (0x8000000B for Machine External Interrupt)
#   mstatus.MPIE <= mstatus.MIE; mstatus.MIE <= 0
# ------------------------------------------------------------------------------
.align 4
trap_entry:
    # Reserve stack frame for caller-saved registers (t0-t4, a0-a1, ra)
    addi    sp, sp, -32
    sw      ra, 0(sp)
    sw      t0, 4(sp)
    sw      t1, 8(sp)
    sw      t2, 12(sp)
    sw      t3, 16(sp)
    sw      t4, 20(sp)
    sw      a0, 24(sp)
    sw      a1, 28(sp)

    # Read mcause to determine trap source
    csrr    t0, mcause

    # Check if bit 31 is set (1 = Interrupt, 0 = Exception)
    srli    t1, t0, 31
    beqz    t1, handle_exception

    # Mask interrupt code: lower 31 bits
    slli    t2, t0, 1
    srli    t2, t2, 1
    li      t3, 11              # 11 = Machine External Interrupt (MEIP)
    bne     t2, t3, trap_exit

    # --------------------------------------------------------------------------
    # Handle Machine External Interrupt (Secure MAC Fault Alarm)
    # --------------------------------------------------------------------------
handle_external_irq:
    lui     t0, 0x80000         # t0 = 0x80000000 (MAC_BASE)
    lw      t1, 20(t0)          # t1 = MAC_STATUS_REG (offset 0x14)

    # Check bit 0 (fault) or bit 2 (rollback)
    andi    t2, t1, 0x05        # bit 0 = fault, bit 2 = rollback
    beqz    t2, trap_exit

    # Clear sticky fault in hardware by writing 1 to bit 0 of MAC_STATUS_REG (W1C)
    li      t3, 1
    sw      t3, 20(t0)          # MAC_STATUS_REG = 1 (Clears fault_sticky & irq line)

    # Increment in-memory trap fault telemetry counter
    la      t4, trap_fault_count
    lw      a0, 0(t4)
    addi    a0, a0, 1
    sw      a0, 0(t4)

    j       trap_exit

handle_exception:
    # Synchronous exception handler (e.g. ECALL, illegal instruction)
    # By default, advance mepc by 4 to prevent infinite exception loop
    csrr    t0, mepc
    addi    t0, t0, 4
    csrw    mepc, t0

trap_exit:
    # Restore context
    lw      ra, 0(sp)
    lw      t0, 4(sp)
    lw      t1, 8(sp)
    lw      t2, 12(sp)
    lw      t3, 16(sp)
    lw      t4, 20(sp)
    lw      a0, 24(sp)
    lw      a1, 28(sp)
    addi    sp, sp, 32

    # Return from Machine-Mode Trap (restores MIE from MPIE and branches to mepc)
    mret

# ------------------------------------------------------------------------------
# Telemetry Helpers
# ------------------------------------------------------------------------------
# C Prototype: uint32_t get_trap_fault_count(void);
get_trap_fault_count:
    la      t0, trap_fault_count
    lw      a0, 0(t0)
    ret

# C Prototype: void clear_trap_fault_count(void);
clear_trap_fault_count:
    la      t0, trap_fault_count
    sw      zero, 0(t0)
    ret

# ------------------------------------------------------------------------------
# Data Section: Telemetry Counters
# ------------------------------------------------------------------------------
.section .data
.align 2
.globl trap_fault_count
trap_fault_count:
    .word 0
