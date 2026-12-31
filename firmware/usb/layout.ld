ENTRY(start)
MEMORY
{
    ROM (rx) : ORIGIN = DEFINED(ram_build) ? 0x20000000 : 0x08000000, LENGTH = DEFINED(ram_build) ? 8K : 128K
    RAM (rw) : ORIGIN = DEFINED(ram_build) ? 0x20002000 : 0x20000000, LENGTH = DEFINED(ram_build) ? 14K : 22K
}
_stack = 0x20005800;
SECTIONS {
    .vectors : { KEEP(*(.vectors)) } >ROM
    .text : { *(.text*) *(.rodata*) . = ALIGN(8); } >ROM
    .data : { . = ALIGN(4); _sdata = .; *(.data*) . = ALIGN(8); _edata = .; } >RAM AT>ROM
    _sidata = LOADADDR(.data);
    .bss (NOLOAD) : { . = ALIGN(8); _sbss = .; *(.bss*) *(COMMON) . = ALIGN(8); _ebss = .; } >RAM
    ASSERT(_ebss + 3072 <= _stack,"stack margin less than 3 KiB")
    ASSERT(SIZEOF(.vectors) == 512,"invalid vector size")
    /DISCARD/ : { *(.comment*) *(.note*) *(.ARM.exidx*) *(.ARM.extab*) }
}
