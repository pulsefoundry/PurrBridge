// PurrBridge R1B, STM32G431CB. SRAM only, start after system reset/halt.
// U6 absent. No load on DUT terminals. All signals referenced to VREF+.
// GPIO PB12 drives RUN, PA7 stays low. Neither USART nor flash is used.
#include "g431.h"
#define SMPR2(a) REG((a),0x18)
#define CAL(a) (REG((a),0xb4)&127)
#define DAC_DOR REG(DAC1,0x2c)
#define N 128u
static const unsigned sweep[]={512,1024,1536,2048,2560,3072,3584,3072,2560,2048,1536,1024,512};
#define NS (sizeof sweep / sizeof sweep[0])
typedef struct { uint32_t sum,lo,hi; } Stats;
typedef struct {
 uint32_t magic,stage,err,hse_ready_ticks,cr,cfgr,cal1,cal2;
 uint32_t vref_cal,n,points,edges,pin_hi,pin_lo,heartbeat,serviced;
 Stats vref, v_adc1,i_adc2,v_adc2,i_adc1,temp;
 struct { uint32_t set,actual; Stats back; } point[NS];
 Stats restored;
 uint32_t last_dor, done, fault;
} Results;
static volatile Results r __attribute__((section(".results")));
static void fault(void) {
 r.fault=REG(0xe000ed00u,0x28);
 r.stage=0xdead;
 drive_off();
 for (;;) {}
}
__attribute__((naked,noreturn)) void start(void) {
 __asm volatile("cpsid i\n movs r0,#0\n msr control,r0\n isb\n ldr r0,=0x20004000\n msr msp,r0\n b run_test");
}
const uintptr_t vt[16] __attribute__((used,section(".vectors"))) = {
 0x20004000,(uintptr_t)start,[2 ... 15]=(uintptr_t)fault
};
static int waitval(volatile uint32_t *p, uint32_t mask, uint32_t val,uint32_t timeout) {
 uint32_t t=TIM_CNT;
 do { if ((*p&mask)==val) return 1; } while ((uint32_t)(TIM_CNT-t)<timeout);
 return 0;
}
static void settle(void) {
 uint32_t t=TIM_CNT;
 while ((uint32_t)(TIM_CNT-t)<2400) {}
}
static int adc_on(unsigned a) {
 ADC_CR(a)=0; ADC_CR(a)=BIT(28); settle();
 ADC_CR(a)=BIT(28)|BIT(31);
 if(!waitval(&ADC_CR(a),BIT(31),0,160000)) return 0;
 settle();
 ADC_CFGR(a)=0; // single conversion, right-aligned, 12 bits
 ADC_SMPR1(a)=0x3fffffff; SMPR2(a)=0x07ffffff; // 640.5 cycles
 ADC_ISR(a)=0x7ff;
 ADC_CR(a)=BIT(28)|1;
 return waitval(&ADC_ISR(a),1,1,160000);
}
static void sample(unsigned a,unsigned ch,volatile Stats *s) {
 if(r.err&((a==ADC1)?4:8))return;
 unsigned sum=0,lo=4095,hi=0;
 ADC_SQR1(a)=ch<<6;
 for(unsigned i=0;i<N+4;i++) {
  ADC_ISR(a)=BIT(2)|BIT(3)|BIT(4);
  ADC_CR(a)=BIT(28)|BIT(2)|1;
  if(!waitval(&ADC_ISR(a),BIT(3),BIT(3),50000) || (ADC_ISR(a)&BIT(4))){
   r.err|=(a==ADC1)?4:8; return;
  }
  unsigned v=ADC_DR(a)&4095;
  if(i>=4) {sum+=v; if(v<lo)lo=v; if(v>hi)hi=v;}
 }
 s->sum=sum; s->lo=lo; s->hi=hi;
}
static void mode(unsigned port,unsigned pin,unsigned val) {
 MODER(port)=(MODER(port)&~(3u<<(2*pin)))|(val<<(2*pin));
}
__attribute__((used,noreturn)) void run_test(void) {
 VTOR=0x20000000; barrier();
 volatile uint32_t *p=(volatile uint32_t *)&r;
 for(unsigned i=0;i<sizeof(r)/4;i++)p[i]=0;
 r.magic=0x50425242; r.stage=1;
 RCC_AHB2ENR |= BIT(0)|BIT(1)|BIT(13)|BIT(16);
 RCC_APB1ENR1 |= BIT(0); (void)RCC_APB1ENR1; barrier();
 drive_off(); mode(PORT_A,7,1);
 BSRR(PORT_B)=7u<<16;
 for(unsigned i=0;i<3;i++)mode(PORT_B,i,1);
 status_led(1); mode(PORT_B,12,1);
 mode(PORT_A,0,3); mode(PORT_A,1,3); mode(PORT_A,4,3);
 TIM_CR1=0; TIM_PSC=0; TIM_ARR=0xffffffff; TIM_EGR=1; TIM_CNT=0; TIM_CR1=1;
 // After reset HSI16, undivided buses. Switch to direct crystal without PLL.
 uint32_t t=TIM_CNT;
 RCC_CR|=BIT(16);
 if(waitval(&RCC_CR,BIT(17),BIT(17),3200000)) {
  r.hse_ready_ticks=TIM_CNT-t;
  RCC_CFGR=2;
  if(!waitval(&RCC_CFGR,12,8,160000)) {r.err|=2; RCC_CFGR=1;}
 } else r.err|=1;
 r.cr=RCC_CR; r.cfgr=RCC_CFGR; r.stage=2;
 uint32_t hz=(r.cfgr&12)==8 ? 8000000u:16000000u;
 ADC_CCR=BIT(17)|BIT(22)|BIT(23); // sync HCLK/2, VREFINT, temperature
 if(!adc_on(ADC1))r.err|=4;
 if(!adc_on(ADC2))r.err|=8;
 r.cal1=CAL(ADC1); r.cal2=CAL(ADC2);
 r.vref_cal=*(volatile const uint16_t*)0x1fff75aa;
 r.n=N; r.points=NS;
 DAC_CR=0; DAC_MCR=0; DAC_DHR=2048; DAC_CR=1;
 settle();
 r.stage=3;
 sample(ADC1,18,&r.vref);
 sample(ADC1,16,&r.temp);
 sample(ADC1,1,&r.v_adc1);
 sample(ADC2,2,&r.i_adc2);
 sample(ADC2,1,&r.v_adc2);
 sample(ADC1,2,&r.i_adc1);
 r.stage=4;
 for(unsigned i=0;i<NS && !(r.err&8);i++){
  unsigned code=sweep[i];
  DAC_DHR=code; settle();
  r.point[i].set=code; r.point[i].actual=DAC_DOR;
  if(DAC_DOR!=code)r.err|=16;
  sample(ADC2,17,&r.point[i].back);
 }
 DAC_DHR=2048; settle();
 sample(ADC2,17,&r.restored);
 r.last_dor=DAC_DOR;
 r.stage=5; barrier(); r.done=0x600d600d;
 // Keep running, toggling the real pin every 500 ms. TIM2 also allows
 // the host to compare the live clock against its independent timebase.
 unsigned on=1; t=TIM_CNT;
 for(;;) {
  uint32_t now=TIM_CNT;
  if((uint32_t)(now-t)>=hz/2) {
   t+=hz/2; on^=1; status_led(on);
   barrier(); (void)REG(PORT_B,0x10);
   if(REG(PORT_B,0x10)&BIT(12)) r.pin_hi++; else r.pin_lo++;
   r.edges++;
  }
  r.heartbeat=now;
 }
}
