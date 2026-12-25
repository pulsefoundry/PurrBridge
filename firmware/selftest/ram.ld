ENTRY(start)
MEMORY { SRAM (rwx) : ORIGIN = 0x20000000, LENGTH = 16K }
SECTIONS {
 .vectors : { KEEP(*(.vectors)) } > SRAM
 .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > SRAM
 .data : { *(.data*) . = ALIGN(4); } > SRAM
 .bss (NOLOAD) : { *(.bss*) *(COMMON) } > SRAM
 ASSERT(SIZEOF(.bss)==0,"No zero-fill runtime")
 ASSERT(. <= 0x20003000,"Image overlaps results")
 .results 0x20003000 (NOLOAD) : { KEEP(*(.results)) } > SRAM
 ASSERT(. <= 0x20003400,"Stack margin")
 /DISCARD/ : { *(.comment*) *(.note*) *(.ARM.exidx*) *(.eh_frame*) }
}
