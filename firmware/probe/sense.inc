#include "hardware/gpio.h"
#include "pico/time.h"
// Use only when no SWD session is active. No push-pull output.
static uint8_t sample_bus(void) {
  return (uint8_t)((gpio_get_all()>>1)&7);
}
static unsigned sense_bus(uint8_t *dest){
  for(unsigned pin=1;pin<=3;++pin){
    gpio_init(pin);
    gpio_disable_pulls(pin);
  }
  busy_wait_us_32(100);
  unsigned n=0;
  dest[n++]=0x53;dest[n++]=sample_bus();
  for(unsigned run=0;run<4;++run){
    for(unsigned pin=2;pin<=3;pin++){
      gpio_set_pulls(pin,run&(1u<<(pin-2)),!(run&(1u<<(pin-2))));
    }
    busy_wait_us_32(200);
    dest[n++]=sample_bus();
    gpio_disable_pulls(2);
    gpio_disable_pulls(3);
    dest[n++]=sample_bus();
    busy_wait_us_32(5); dest[n++]=sample_bus();
    busy_wait_us_32(45);dest[n++]=sample_bus();
    busy_wait_us_32(950);dest[n++]=sample_bus();
  }
  for(unsigned pin=1;pin<=3;pin++)gpio_deinit(pin);
  return n;
}
