/* File: sw/src/link.ld
 * Harvard linker script for riscv-secure-aes (16 KB IMEM, 4 KB DMEM).
 */

OUTPUT_ARCH(riscv)
ENTRY(_boot)

MEMORY
{
    IMEM_BOOT (rx)  : ORIGIN = 0x00000000, LENGTH = 0x0000000C
    IMEM      (rx)  : ORIGIN = 0x0001000C, LENGTH = 0x00003FF4
    DMEM      (rw)  : ORIGIN = 0x00000100, LENGTH = 0x00000F00
}

SECTIONS
{
    .text.boot : ALIGN(4)
    {
        KEEP(*(.text.boot))
    } > IMEM_BOOT

    .text : ALIGN(4)
    {
        KEEP(*(.text.startup*))
        *(.text*)
    } > IMEM

    .rodata : ALIGN(4)
    {
        *(.rodata*)
        *(.srodata*)
    } > DMEM

    .data : ALIGN(4)
    {
        *(.data*)
        *(.sdata*)
    } > DMEM

    .bss : ALIGN(4)
    {
        __bss_start = .;
        *(.bss*)
        *(.sbss*)
        *(COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > DMEM

    _stack_top = 0x00000FFC;

    /DISCARD/ :
    {
        *(.note.gnu.build-id)
        *(.comment)
        *(.eh_frame)
    }
}
