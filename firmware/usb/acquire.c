#include "g431.h"
#include "acquire.h"

static volatile uint16_t adc_buf[2][2*PB_FRAME] __attribute__((aligned(4)));
static uint16_t wave[PB_MAX_DAC] __attribute__((aligned(4)));
static uint32_t hclk=16000000u;

static int await_bits(volatile uint32_t *reg, uint32_t mask, uint32_t want) {
    for (unsigned n=0;n<2000000;n++) if ((*reg & mask)==want) return 1;
    return 0;
}
static void delay_us(unsigned us) {
    uint32_t start=DWT_CYCLE;
    while ((uint32_t)(DWT_CYCLE-start)<us*(PB_CLOCK/1000000u)) {}
}
static const char *clocks(void) {
    /* Power-on defaults: HSI16, voltage scale 1. Switch first to HSE. */
    RCC_CR|=BIT(16);
    if (!await_bits(&RCC_CR,BIT(17),BIT(17))) return "HSE";
    RCC_CFGR=2;
    if (!await_bits(&RCC_CFGR,12,8)) return "SW_HSE";
    hclk=8000000u;
#ifndef PB_DIRECT
    RCC_APB1ENR1|=BIT(28);
    (void)RCC_APB1ENR1;
    if ((PWR_CR1&(3u<<9))!=BIT(9) || !await_bits(&PWR_SR2,BIT(10),0)) return "VOS";
    /* Conservative latency at 64 MHz, configure before increasing SYSCLK. */
    FLASH_ACR=(FLASH_ACR&~15u)|3u;
    if (!await_bits(&FLASH_ACR,15u,3u)) return "LATENCY";
    RCC_CR&=~BIT(24);
    if (!await_bits(&RCC_CR,BIT(25),0)) return "PLL_OFF";
    /* HSE / 2 x 32 / 2 = 64 MHz. APB1 and APB2 run undivided. */
    RCC_PLLCFGR=3u|(1u<<4)|(32u<<8)|BIT(24);
    RCC_CR|=BIT(24);
    if (!await_bits(&RCC_CR,BIT(25),BIT(25))) return "PLL";
    RCC_CFGR=3;
    if (!await_bits(&RCC_CFGR,12,12)) return "SW_PLL";
    hclk=64000000u;
#endif
    RCC_AHB1ENR|=BIT(0)|BIT(2);
    RCC_AHB2ENR|=BIT(13)|BIT(16);
    RCC_APB1ENR1|=BIT(0)|BIT(4);
    (void)RCC_APB1ENR1;
    DEMCR|=BIT(24);
    DWT_CYCLE=0;
    DWT_CTRL|=1u;
    barrier();
    for (volatile unsigned i=0;i<20;i++) {}
    if (!DWT_CYCLE) return "CYCCNT";
    return 0;
}
uint32_t clock_hz(void) { return hclk; }
static void mode(uint32_t port,unsigned pin,unsigned m) {
    MODER(port)=(MODER(port)&~(3u<<(2*pin)))|(m<<(2*pin));
}
static void range_select(unsigned range) {
    /* PB0,1,2 = R31,R32,R33. Range 3 leaves just the permanent R30. */
    uint32_t on=range<3 ? BIT(range) : 0;
    BSRR(PORT_B)=on|((7u^on)<<16);
}
static int adc_init(uint32_t adc,unsigned index) {
    ADC_CR(adc)=0;             /* leave deep power down */
    ADC_CR(adc)=BIT(28);
    delay_us(40);
    ADC_CR(adc)=BIT(28)|BIT(31);      /* single-ended calibration */
    if (!await_bits(&ADC_CR(adc),BIT(31),0)) return 0;
    delay_us(5);
    ADC_SMPR1(adc)=3u<<(3*index);     /* 24.5 sampling + 12.5 conversion cycles */
    ADC_SQR1(adc)=index<<6;
    ADC_CFGR(adc)=BIT(0)|BIT(1)|(11u<<5)|BIT(10);  /* DMA circular, TIM2_TRGO rising */
    ADC_ISR(adc)=0x7ffu;
    ADC_CR(adc)=BIT(28)|1;
    return await_bits(&ADC_ISR(adc),1,1);
}
const char *platform_start(void) {
    RCC_AHB2ENR|=3; (void)RCC_AHB2ENR;
    drive_off();
    range_select(0);
    status_led(0);
    mode(PORT_A,7,1);
    for (unsigned i=0;i<=2;i++) mode(PORT_B,i,1);
    mode(PORT_B,12,1);
    mode(PORT_A,0,3); mode(PORT_A,1,3); mode(PORT_A,4,3);
    const char *err=clocks();
    if (err) return err;
    ADC_CCR=(PB_CLOCK==8000000 ? 1u : 2u)<<16; /* HCLK or HCLK/2 */
    if (!adc_init(ADC1,1)) return "ADC1";
    if (!adc_init(ADC2,2)) return "ADC2";
    DAC_MCR=0; /* output buffer, HCLK <= 64 MHz */
    DAC_CR=1;
    DAC_DHR=2048;
    delay_us(30000);  /* VMID divider RC = 5 ms */
    return 0;
}
static void dma(unsigned c, unsigned req, volatile uint32_t *periph, volatile uint16_t *mem,
                unsigned words, int to_periph) {
    DMA_CCR(c)=0;
    MUX_REQ(c)=req;
    DMA_PAR(c)=(uintptr_t)periph;
    DMA_MAR(c)=(uintptr_t)mem;
    DMA_NDTR(c)=words;
    /* Circular, increment 16-bit SRAM. The DAC needs a 32-bit bus write,
       so DMA zero-extends each LUT entry. ADC reads are halfwords. */
    DMA_CCR(c)=BIT(5)|BIT(7)|(to_periph?BIT(9):BIT(8))|BIT(10)|(2u<<12)|(to_periph?BIT(4):0)|1u;
}
/* Only assert the requested action bit. Writing back ADSTART when
 * stopping a conversion would interfere with the self-clearing bits. */
static int adc_stop(uint32_t a) {
    if (ADC_CR(a)&BIT(2)) ADC_CR(a)=BIT(28)|BIT(4);
    return await_bits(&ADC_CR(a),BIT(4)|BIT(2),0);
}
static const char *capture(const Timing *t,unsigned g,Measurement *out) {
    /* Arm both ADCs before the first update. Complete full DMA laps, keep the
       second half of the last lap, reject overrun or unequal write pointers. */
    drive_off();
    range_select(g);
    delay_us(1500);
    TIM_CR1=0; TIM_CR2=0;
    TIM_PSC=0; TIM_ARR=t->ticks-1; TIM_EGR=1; TIM_CNT=0;
    TIM_CR2=2u<<4;             /* TIM2 update -> both ADCs */
    T6_CR1=0; T6_CR2=0;
    T6_PSC=0; T6_ARR=t->dac_ticks-1; T6_EGR=1; T6_CNT=0;
    T6_CR2=2u<<4;              /* TIM6 update -> DAC1 channel 1 */
    DMA_IFCR=0xfffu;
    ADC_ISR(ADC1)=0x7ffu; ADC_ISR(ADC2)=0x7ffu;
    DAC_CR=0;
    DAC_SR=BIT(13);
    dma(0,6,&DAC_DHR,wave,t->dac_n,1);
    dma(1,5,&ADC_DR(ADC1),adc_buf[0],2*PB_FRAME,0);
    dma(2,36,&ADC_DR(ADC2),adc_buf[1],2*PB_FRAME,0);
    DAC_DHR=t->bias ? PB_BIAS_CODE : 2048u;
    DAC_CR=(7u<<2)|BIT(1)|BIT(12)|1u;
    delay_us(30);
    if (t->bias) {
        T6_CR1=1;
        delay_us(2000);
        uint32_t r=REG(DAC1,0x2c);
        if (r<2130 || r>2834 || DAC_SR&BIT(13) || DMA_ISR&BIT(3)) return "BIAS";
        BSRR(PORT_A)=BIT(7);
        barrier();
        delay_us(145000);
    }
    ADC_CR(ADC1)=BIT(28)|BIT(2)|1u; ADC_CR(ADC2)=BIT(28)|BIT(2)|1u;
    if (t->mv && !t->bias) BSRR(PORT_A)=BIT(7);
    delay_us(90);
    barrier();
    uint32_t half_cycles=PB_FRAME*t->ticks;
    unsigned laps=1;
    while ((2*laps-1)*half_cycles<14*(PB_CLOCK/1000)) ++laps;
    const uint32_t completed=BIT(5)|BIT(9);
    const char *err=0;
    if (!t->bias) T6_CR1=1;
    TIM_CR1=1;
    for (unsigned lap=0;lap<laps;lap++) {
        uint32_t start=DWT_CYCLE;
        while ((DMA_ISR&completed)!=completed) {
            if (DMA_ISR&(BIT(3)|BIT(7)|BIT(11))) {err="DMA";break;}
            if (DAC_SR&BIT(13)) {err="DAC_UNDERRUN";break;}
            if ((ADC_ISR(ADC1)|ADC_ISR(ADC2))&BIT(4)) {err="ADC_OVERRUN";break;}
            if ((uint32_t)(DWT_CYCLE-start)>2*half_cycles+PB_CLOCK/20) {err="TIMEOUT";break;}
        }
        if (err) break;
        DMA_IFCR=completed;
    }
    drive_off();
    TIM_CR1=0;
    T6_CR1=0;
    delay_us(5);   /* let any final conversion finish */
    int a1=adc_stop(ADC1),a2=adc_stop(ADC2);
    if (!a1 || !a2) err="ADC_STOP";
    if (!err && (DMA_NDTR(1)!=DMA_NDTR(2) ||
        (DMA_NDTR(1)!=0 && DMA_NDTR(1)<=PB_FRAME))) err="ADC_SYNC";
    if (!err && ((ADC_ISR(ADC1)|ADC_ISR(ADC2))&BIT(4))) err="ADC_OVERRUN";
    if (!err && (DAC_SR&BIT(13))) err="DAC_UNDERRUN";
    DAC_CR=0;
    for (unsigned c=0;c<3;c++) DMA_CCR(c)=0;
    barrier();
    DAC_CR=1;
    DAC_DHR=2048;
    range_select(0);
    if (err) return err;
    demodulate(&adc_buf[0][PB_FRAME],t->n,&out->volt);
    demodulate(&adc_buf[1][PB_FRAME],t->n,&out->current);
    out->flags=health(&out->volt,&out->current);
    out->range=g;
    return 0;
}

void off(void) {
    drive_off();
    TIM_CR1=0; T6_CR1=0;
    DAC_CR=0;
    for (unsigned c=0;c<3;c++) DMA_CCR(c)=0;
    DAC_CR=1; DAC_DHR=2048;
    range_select(0);
    barrier();
}
int safe_idle(void) {
    return !(REG(PORT_A,0x14)&BIT(7)) && !(REG(PORT_A,0x10)&BIT(7)) &&
           (REG(PORT_B,0x14)&7)==1 && TIM_CR1==0 && T6_CR1==0 &&
           REG(DAC1,0x2c)==2048 && !(DMA_CCR(0)&1) && !(DMA_CCR(1)&1) && !(DMA_CCR(2)&1);
}
const char *measure(const Timing *t,int requested,Measurement *out) {
    if (!safe_idle()) return "NOT_IDLE";
    if (!t->dac_n || t->dac_n>PB_MAX_DAC || requested < -1 || requested>3 ||
        t->mv>PB_MAX_MV || (t->mv && t->mv<100)) return "LIMITS";
    if (t->bias && (requested!=0 || (t->hz!=100 && t->hz!=120 && t->hz!=200)
        || t->mv<100 || t->mv>200)) return "BIAS_RANGE";
    sine_codes(t,wave);
    if (t->bias) {
        for (unsigned i=0;i<t->dac_n;i++)
            if (wave[i]<2130 || wave[i]>2834) return "BIAS";
    }
    const char *err=range_run(t,requested,out,capture);
    off();
    delay_us(t->bias ? 160000 : 30);
    if (!safe_idle()) return "NOT_IDLE";
    if (err) return err;
    if (t->bias && (out->volt.low<1680000 || out->volt.dc<2070000 || out->volt.dc>2530000)) return "BIAS";
    return 0;
}
uint16_t sample_code(unsigned channel,unsigned k) {
    return adc_buf[channel][PB_FRAME+k];
}
