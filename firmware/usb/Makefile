PREFIX ?= arm-none-eabi-
CC = $(PREFIX)gcc
OBJCOPY = $(PREFIX)objcopy
SIZE = $(PREFIX)size
CPU = -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
CFLAGS = $(CPU) -std=gnu11 -Os -ffreestanding -fno-builtin -fdata-sections -ffunction-sections -fno-unwind-tables -fno-asynchronous-unwind-tables -Wall -Wextra -Wshadow -Werror
LDFLAGS = -nostdlib -Tlayout.ld -Wl,--gc-sections -Wl,--build-id=none
SRC = startup.c main.c protocol.c acquire.c bridge.c
DEPS = $(SRC) g431.h acquire.h bridge.h instrument.h layout.ld Makefile
BUILD = build
.PHONY: all clean
all: $(BUILD)/PurrBridge-R1B.bin $(BUILD)/PurrBridge-R1B.hex $(BUILD)/ram.bin
	$(SIZE) $(BUILD)/*.elf
$(BUILD):
	mkdir -p $@
$(BUILD)/PurrBridge-R1B.elf: $(DEPS) | $(BUILD)
	$(CC) $(CFLAGS) $(EXTRA) $(LDFLAGS) $(SRC) -lgcc -o $@
$(BUILD)/ram.elf: $(DEPS) | $(BUILD)
	$(CC) $(CFLAGS) $(EXTRA) -DPB_RAM -Wl,--defsym=ram_build=1 $(LDFLAGS) $(SRC) -lgcc -o $@
%.bin: %.elf
	$(OBJCOPY) -O binary $< $@
%.hex: %.elf
	$(OBJCOPY) -O ihex $< $@
clean:
	rm -f $(BUILD)/*.elf $(BUILD)/*.bin $(BUILD)/*.hex
