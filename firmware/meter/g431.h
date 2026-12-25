#ifndef PB_G431_H
#define PB_G431_H
/* Register names and bit locations used on the STM32G431CBT6.
 * See ST RM0440 and the G431 device datasheet (LQFP48).
 * All code runs in privileged thread mode with polling, no interrupts.
 */
#include <stdint.h>
#define BIT(n) (1u<<(n))
#define REG(a,o) (*(volatile uint32_t *)((uintptr_t)(a)+(o)))
#define RCC      0x40021000u
#define PWR      0x40007000u
#define FLASH    0x40022000u
#define PORT_A   0x48000000u
#define PORT_B   0x48000400u
#define UART1    0x40013800u
#define UART3    0x40004800u
#define TIMER2   0x40000000u
#define TIMER6   0x40001000u
#define ADC1     0x50000000u
#define ADC2     0x50000100u
#define ADC12    0x50000300u
#define DAC1     0x50000800u
#define DMA1     0x40020000u
#define MUX1     0x40020800u
#define UID      0x1fff7590u
#define RCC_CR       REG(RCC,0x00)
#define RCC_CFGR     REG(RCC,0x08)
#define RCC_PLLCFGR  REG(RCC,0x0c)
#define RCC_AHB1ENR  REG(RCC,0x48)
#define RCC_AHB2ENR  REG(RCC,0x4c)
#define RCC_APB1ENR1 REG(RCC,0x58)
#define RCC_APB2ENR  REG(RCC,0x60)
#define PWR_CR1      REG(PWR,0)
#define PWR_SR2      REG(PWR,0x14)
#define PWR_CR5      REG(PWR,0x80)
#define FLASH_ACR    REG(FLASH,0)
#define MODER(p)     REG((p),0)
#define PUPDR(p)     REG((p),0x0c)
#define BSRR(p)      REG((p),0x18)
#define AFRH(p)      REG((p),0x24)
#define U_CR1(p)     REG((p),0)
#define U_BRR(p)     REG((p),0x0c)
#define U_ISR(p)     REG((p),0x1c)
#define U_ICR(p)     REG((p),0x20)
#define U_RDR(p)     REG((p),0x24)
#define U_TDR(p)     REG((p),0x28)
#define TIM_CR1      REG(TIMER2,0)
#define TIM_CR2      REG(TIMER2,0x04)
#define TIM_EGR      REG(TIMER2,0x14)
#define TIM_CNT      REG(TIMER2,0x24)
#define TIM_PSC      REG(TIMER2,0x28)
#define TIM_ARR      REG(TIMER2,0x2c)
#define T6_CR1       REG(TIMER6,0)
#define T6_CR2       REG(TIMER6,4)
#define T6_EGR       REG(TIMER6,0x14)
#define T6_CNT       REG(TIMER6,0x24)
#define T6_PSC       REG(TIMER6,0x28)
#define T6_ARR       REG(TIMER6,0x2c)
#define ADC_ISR(p)   REG((p),0)
#define ADC_CR(p)    REG((p),8)
#define ADC_CFGR(p)  REG((p),0x0c)
#define ADC_SMPR1(p) REG((p),0x14)
#define ADC_SQR1(p)  REG((p),0x30)
#define ADC_DR(p)    REG((p),0x40)
#define ADC_CCR      REG(ADC12,8)
#define DAC_CR       REG(DAC1,0)
#define DAC_DHR      REG(DAC1,8)
#define DAC_SR       REG(DAC1,0x34)
#define DAC_MCR      REG(DAC1,0x3c)
#define DMA_ISR      REG(DMA1,0)
#define DMA_IFCR     REG(DMA1,4)
#define DMA_CCR(c)   REG(DMA1,8+20u*(c))
#define DMA_NDTR(c)  REG(DMA1,12+20u*(c))
#define DMA_PAR(c)   REG(DMA1,16+20u*(c))
#define DMA_MAR(c)   REG(DMA1,20+20u*(c))
#define MUX_REQ(c)   REG(MUX1,4u*(c))
#define DWT_CYCLE    REG(0xe0001000u,4)
#define DWT_CTRL     REG(0xe0001000u,0)
#define DEMCR        REG(0xe000ed00u,0xfc)
#define CPACR        REG(0xe000ed00u,0x88)
#define VTOR         REG(0xe000ed00u,8)
static inline void barrier(void) { __asm volatile("dsb\nisb" ::: "memory"); }
static inline void drive_off(void) { BSRR(PORT_A)=BIT(7+16); }
static inline void status_led(int on) { BSRR(PORT_B)=on?BIT(12):BIT(28); }
#endif
