#include "instrument.h"
#include "g431.h"

#define IWDG_KR REG(0x40003000u,0)
#define IWDG_PR REG(0x40003000u,4)
#define IWDG_RLR REG(0x40003000u,8)
#define IWDG_SR REG(0x40003000u,12)

static void watchdog_start(void) {
#ifndef PB_RAM
    /* Approx. 3 s at nominal LSI. No refresh while stimulus is active. */
    IWDG_KR=0xcccc;
    IWDG_KR=0x5555;
    IWDG_PR=3; IWDG_RLR=2999;
    for (uint32_t n=0;IWDG_SR && n<2000000;n++) {}
    IWDG_KR=0xaaaa;
#endif
}
void watchdog_feed(void) {
#ifndef PB_RAM
    IWDG_KR=0xaaaa;
#endif
}
void led(int on) { status_led(on); }

static void uart_init(void) {
    RCC_APB2ENR|=BIT(14);
    (void)RCC_APB2ENR;
    U_CR1(UART1)=0;
    U_BRR(UART1)=(clock_hz()+57600u)/115200u;
    AFRH(PORT_A)=(AFRH(PORT_A)&~0xff0u)|0x770u;
    PUPDR(PORT_A)=(PUPDR(PORT_A)&~(15u<<18))|(5u<<18);
    MODER(PORT_A)=(MODER(PORT_A)&~(15u<<18))|(10u<<18);
    U_CR1(UART1)=BIT(0)|BIT(2)|BIT(3);
}
static void put_char(char c) {
    for (unsigned n=0;n<100000;n++) {
        if (U_ISR(UART1)&BIT(7)) { U_TDR(UART1)=(uint8_t)c; return; }
    }
}
int main(void) {
    const char *fault=platform_start();
    if (!fault && !safe_idle()) fault="NOT_IDLE";
    if (fault) { drive_off(); led(1); }
    uart_init();
    protocol_init(put_char,fault);
    watchdog_start();
    static Receiver rx;
    uint32_t last=0;
    for (;;) {
        watchdog_feed();
        uint32_t s=U_ISR(UART1);
        if (s&15) U_ICR(UART1)=s&15;
        if (s&(BIT(5)|15)) {
            unsigned c=(s&BIT(5)) ? U_RDR(UART1)&255u : 0;
            protocol_input(&rx,c,s&15);
            last=DWT_CYCLE;
        } else if (rx.pos && (uint32_t)(DWT_CYCLE-last)>clock_hz()/4) {
            protocol_idle_timeout(&rx);
        }
    }
}
