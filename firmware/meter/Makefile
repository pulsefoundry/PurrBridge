PREFIX ?= arm-none-eabi-
CC = $(PREFIX)gcc
OBJCOPY = $(PREFIX)objcopy
SIZE = $(PREFIX)size
CPU = -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
CFLAGS = $(CPU) -std=gnu11 -Os -ffreestanding -fno-builtin -fdata-sections -ffunction-sections -fno-unwind-tables -fno-asynchronous-unwind-tables -Wall -Wextra -Wshadow -Werror
LDFLAGS = -nostdlib -Tram.ld -Wl,--gc-sections -Wl,--build-id=none
SRC = drive.c acquire.c bridge.c
HDR = g431.h acquire.h bridge.h
TARGET = meter

.PHONY: all clean
all: $(TARGET).bin
	$(SIZE) $(TARGET).elf
$(TARGET).elf: $(SRC) $(HDR) ram.ld
	$(CC) $(CFLAGS) $(LDFLAGS) $(SRC) -lgcc -o $@
%.bin: %.elf
	$(OBJCOPY) -O binary $< $@
%.hex: %.elf
	$(OBJCOPY) -O ihex $< $@
clean:
	rm -f $(TARGET).bin $(TARGET).hex $(TARGET).elf
