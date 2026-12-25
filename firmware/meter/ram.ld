ENTRY(start)
MEMORY { SRAM (rwx) : ORIGIN = 0x20000000, LENGTH = 22K }
SECTIONS {
 .vectors : { KEEP(*(.vectors)) } > SRAM
 .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > SRAM
 .data : { *(.data*) . = ALIGN(4); } > SRAM
 .bss (NOLOAD) : { . = ALIGN(4); _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > SRAM
 ASSERT(. <= 0x20004000,"Code or DMA overlaps mailbox")
 .mailbox 0x20004000 (NOLOAD) : { KEEP(*(.mailbox)) } > SRAM
 ASSERT(. <= 0x20004600,"Stack margin")
 /DISCARD/ : { *(.comment*) *(.note*) *(.ARM.exidx*) *(.eh_frame*) }
}
