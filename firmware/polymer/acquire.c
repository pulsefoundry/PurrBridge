#include "g431.h"
#include "acquire.h"

static volatile uint16_t adc_buf[2][2*PB_FRAME] __attribute__((aligned(4)));
static uint16_t wave[PB_MAX_DAC] __attribute__((aligned(4)));
static uint32_t use_hse;

static int await_bits(volatile uint32_t *reg, uint32_t mask, uint32_t want) {
    for (unsigned n=0;n<2000000;n++) if ((*reg & mask)==want) return 1;
    return 0;
}
static void delay_us(unsigned us) {
    uint32_t start=DWT_CYCLE;
    while ((uint32_t)(DWT_CYCLE-start)<us*(PB_CLOCK/1000000u)) {}
}
static void clocks(void) {
    /* Match the previous self-test: direct 8 MHz crystal, no PLL. */
    RCC_CR |= BIT(16);
    use_hse=(uint32_t)await_bits(&RCC_CR,BIT(17),BIT(17));
    if (use_hse) {
        RCC_CFGR=2;
        use_hse=(uint32_t)await_bits(&RCC_CFGR,12,8);
    }
    RCC_AHB1ENR |= BIT(0)|BIT(2);
    RCC_AHB2ENR |= BIT(0)|BIT(1)|BIT(13)|BIT(16);
    RCC_APB1ENR1 |= BIT(0)|BIT(4);

    (void)RCC_APB2ENR;
    DEMCR |= BIT(24);
    DWT_CYCLE=0;
    DWT_CTRL |= 1u;
    barrier();
}
const char *clock_name(void) { return use_hse?"HSE":"HSI"; }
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
    ADC_SMPR1(adc)=3u<<(3*index);     /* 24.5 sampling + 12.5 conversion at 8 MHz */
    ADC_SQR1(adc)=index<<6;
    ADC_CFGR(adc)=BIT(0)|BIT(1)|(11u<<5)|BIT(10);  /* DMA circular, TIM2_TRGO rising */
    ADC_ISR(adc)=0x7ffu;
    ADC_CR(adc)=BIT(28)|1;
    return await_bits(&ADC_ISR(adc),1,1);
}
const char *platform_start(void) {
    clocks();
    drive_off();
    range_select(0);
    status_led(0);
    mode(PORT_A,7,1);
    for (unsigned i=0;i<=2;i++) mode(PORT_B,i,1);
    mode(PORT_B,12,1);
    mode(PORT_A,0,3); mode(PORT_A,1,3); mode(PORT_A,4,3);
    ADC_CCR=1u<<16; /* synchronous HCLK/1, 8 MHz, no APB divider */
    if (!adc_init(ADC1,1)) return "ADC1";
    if (!adc_init(ADC2,2)) return "ADC2";
    DAC_MCR=0; /* output buffer, HCLK 8 MHz */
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
// Use only the 100 ohm feedback range. The drive stays isolated until
// a positive, bounded waveform is present. Maintain DC during the batch.
void burst_end(void) {
    drive_off(); barrier();
    TIM_CR1=0; T6_CR1=0;
    DAC_CR=0; DMA_CCR(0)=0; DAC_CR=1; DAC_DHR=2048;
    range_select(0);
    // VM-return buffer and 100+47 ohms discharge a 47 uF DUT.
    delay_us(160000);
}
const char *burst_start(const Timing *t) {
    DEMCR |= BIT(24); DWT_CTRL |= 1; barrier();
    drive_off(); range_select(0); delay_us(1500);
    if (!t->mv) return 0;
    if (t->mv<100 || t->mv>200 || !t->dac_n || t->dac_n>PB_MAX_DAC) return "RANGE";
    sine_codes(t,wave);
    for(unsigned j=0;j<t->dac_n;j++)
        if(wave[j]<2130 || wave[j]>2834) return "BIAS";
    T6_CR1=0; T6_CR2=0;
    T6_PSC=0; T6_ARR=t->dac_ticks-1; T6_EGR=1; T6_CNT=0;
    T6_CR2=2u<<4;
    DMA_IFCR=0xfffu;
    DAC_CR=0; DAC_SR=BIT(13);
    dma(0,6,&DAC_DHR,wave,t->dac_n,1);
    DAC_DHR=PB_BIAS_CODE;
    DAC_CR=(7u<<2)|BIT(1)|BIT(12)|1u;
    delay_us(30);
    T6_CR1=1;
    delay_us(2000);
    const uint32_t r=REG(DAC1,0x2c);
    if (DAC_SR&BIT(13)) return "DAC_UNDERRUN";
    if (DMA_ISR&BIT(3)) return "DMA";
    if (r<2130 || r>2834) return "BIAS";
    BSRR(PORT_A)=BIT(7); barrier();
    delay_us(145000); // over 17 time constants for 47 uF +20%
    return 0;
}
static const char *capture(const Timing *t,unsigned g,Measurement *out) {
    if (g!=0) return "RANGE";
    TIM_CR1=0; TIM_CR2=0;
    TIM_PSC=0; TIM_ARR=t->ticks-1; TIM_EGR=1; TIM_CNT=0;
    TIM_CR2=2u<<4;
    DMA_IFCR=0xff0u;
    ADC_ISR(ADC1)=0x7ffu; ADC_ISR(ADC2)=0x7ffu;
    dma(1,5,&ADC_DR(ADC1),adc_buf[0],2*PB_FRAME,0);
    dma(2,36,&ADC_DR(ADC2),adc_buf[1],2*PB_FRAME,0);
    ADC_CR(ADC1)=BIT(28)|BIT(2)|1u; ADC_CR(ADC2)=BIT(28)|BIT(2)|1u;
    delay_us(20); barrier();
    uint32_t half_cycles=PB_FRAME*t->ticks;
    unsigned laps=1;
    while ((2*laps-1)*half_cycles<14*(PB_CLOCK/1000)) ++laps;
    const uint32_t completed=BIT(5)|BIT(9);
    const char *err=0;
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
    TIM_CR1=0;
    delay_us(5);   /* let any final conversion finish */
    int a1=adc_stop(ADC1),a2=adc_stop(ADC2);
    if (!a1 || !a2) err="ADC_STOP";
    if (!err && (DMA_NDTR(1)!=DMA_NDTR(2) ||
        (DMA_NDTR(1)!=0 && DMA_NDTR(1)<=PB_FRAME))) err="ADC_SYNC";
    if (!err && ((ADC_ISR(ADC1)|ADC_ISR(ADC2))&BIT(4))) err="ADC_OVERRUN";
    if (!err && (DAC_SR&BIT(13))) err="DAC_UNDERRUN";
    for (unsigned c=1;c<3;c++) DMA_CCR(c)=0;
    barrier();
    if (err) return err;
    demodulate(&adc_buf[0][PB_FRAME],t->n,&out->volt);
    demodulate(&adc_buf[1][PB_FRAME],t->n,&out->current);
    out->flags=health(&out->volt,&out->current);
    out->range=g;
    return 0;
}

const char *measure(const Timing *t, int requested, Measurement *out) {
    return capture(t,(unsigned)requested,out);
}
uint16_t sample_code(unsigned channel,unsigned k) { return adc_buf[channel][PB_FRAME+k]; }

uintptr_t frame_ptr(unsigned ch){return (uintptr_t)&adc_buf[ch][PB_FRAME];}
