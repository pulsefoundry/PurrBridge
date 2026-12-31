/* Both builds share the same application. The linker sets the vector base. */
#include "g431.h"
extern uint32_t _stack, _sidata, _sdata, _edata, _sbss, _ebss;
extern int main(void);

static void fault(void) {
    __asm volatile("cpsid i");
    if (RCC_AHB2ENR&1u) drive_off();
    if (RCC_AHB2ENR&2u) { BSRR(PORT_B)=BIT(0)|BIT(17)|BIT(18); status_led(1); }
    for (;;) __asm volatile("nop");
}
void start(void);
__attribute__((section(".vectors"),used))
const uintptr_t vectors[128] = {
    (uintptr_t)&_stack, (uintptr_t)start, [2 ... 127]=(uintptr_t)fault
};
void start(void) {
    __asm volatile("cpsid i");
    VTOR=(uint32_t)vectors;
    CPACR|=0x00f00000u;
    barrier();
    uint32_t *s=&_sidata;
    for (uint32_t *p=&_sdata;p<&_edata;p++) *p=*s++;
    for (uint32_t *p=&_sbss;p<&_ebss;p++) *p=0;
    (void)main();
    fault();
}
