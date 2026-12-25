CC=arm-none-eabi-gcc
CFLAGS=-std=gnu11 -mcpu=cortex-m4 -mthumb -Os -g -Wall -Wextra -Werror -ffreestanding -fno-builtin -fno-unwind-tables -fno-asynchronous-unwind-tables -nostdlib
selftest.bin: selftest.elf
	arm-none-eabi-objcopy -O binary $< $@
selftest.elf: selftest.c ram.ld g431.h
	$(CC) $(CFLAGS) -Wl,-T,ram.ld -Wl,--build-id=none -o $@ selftest.c
