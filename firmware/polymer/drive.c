// PurrBridge R1B. RAM only, one finite stimulus burst per host request.
// DUT must be a passive component, isolated and discharged. U8 not required.
#include "g431.h"
#include "acquire.h"
#define MAX_REPS 12
typedef struct {
 uint32_t signature, state, error, ticket;   // 0x00
 uint32_t hz,mv,g,reps;                    // 0x10, G0 only
 uint32_t complete, vptr, iptr, last;      // 0x20
 uint32_t cr,cfgr,safe, cycles;             // 0x30
 Timing t; uint32_t faults,errorptr;        // 0x40
 Measurement m[MAX_REPS];                  // 0x60
} Box;
static volatile Box b __attribute__((section(".mailbox")));
_Static_assert(__builtin_offsetof(Box,m)==96 && sizeof(Measurement)==48,"layout");
extern uint32_t _sbss,_ebss;
static void off(void){
 drive_off(); status_led(0);
 BSRR(PORT_B)=BIT(0)|BIT(17)|BIT(18);
 barrier();
 b.safe=(REG(PORT_A,0x14)&BIT(7))|(REG(PORT_B,0x14)&7u);
}
static void fault(void){
 drive_off(); TIM_CR1=0; T6_CR1=0;
 b.faults=REG(0xe000ed00u,0x28); b.state=0xdead; status_led(1);
 for(;;){}
}
__attribute__((naked,noreturn)) void start(void){
 __asm volatile("cpsid i\n movs r0,#0\n msr control,r0\n isb\n ldr r0,=0x20005800\n msr msp,r0\n b run");
}
const uintptr_t vt[16] __attribute__((used,section(".vectors"))) = {
 0x20005800,(uintptr_t)start,[2 ... 15]=(uintptr_t)fault
};
static unsigned err_id(const char *e){
 const char * const names[]={"ADC1","ADC2","DMA","DAC_UNDERRUN","ADC_OVERRUN","TIMEOUT","ADC_STOP","ADC_SYNC","RANGE"};
 if (!e)return 0;
 if(e[0]=='B')return 13;
 for(unsigned j=0;j<sizeof(names)/sizeof(names[0]);j++){
  const char *p=e,*q=names[j];while(*p&&*p==*q){p++;q++;}if(!*p&&!*q)return 1+j;
 }
 return 10;
}
__attribute__((used,noreturn)) void run(void){
 VTOR=0x20000000; CPACR|=15u<<20; barrier();
 for(volatile uint32_t *p=&_sbss;p<&_ebss;p++)*p=0;
 for(unsigned j=0;j<sizeof(b)/4;j++)((volatile uint32_t*)&b)[j]=0;
 b.signature=0x50424d33; b.state=1;
 const char *err=platform_start();
 off(); b.cr=RCC_CR;b.cfgr=RCC_CFGR;b.vptr=frame_ptr(0);b.iptr=frame_ptr(1);
 if(err || *clock_name()!='H'||clock_name()[2]!='E'||(b.cfgr&255)!=10) {
  b.error=err?err_id(err):11; b.state=0xdead; for(;;){}
 }
 b.state=2;
 for(;;){
  unsigned ticket=b.ticket;
  if(ticket==b.last||!ticket)continue;
  b.state=3; b.complete=0;
  const unsigned hz=b.hz,mv=b.mv,g=b.g,reps=b.reps;
  Timing t;
  b.error=0; b.errorptr=0;
  if (hz<100||hz>1000||mv>200||(mv&&mv<100)||g!=0||reps==0||reps>MAX_REPS||
      !timing(&t,hz,mv?mv:100)){
   b.error=12;
  }else{
   t.mv=mv; b.t=t;
   uint32_t t0=DWT_CYCLE;
   status_led(1);
   err=burst_start(&t);
   if(err){b.error=err_id(err);b.errorptr=(uintptr_t)err;}
   for(unsigned j=0;!err && j<reps;j++){
    Measurement m;
    err=measure(&t,(int)g,&m);
    if(err){b.error=err_id(err);b.errorptr=(uintptr_t)err;break;}
    b.m[j]=m;b.complete=j+1;
    if(m.flags&(V_CLIP|I_CLIP))break;
    if(mv && (m.volt.low < 1680000 || m.volt.dc < 2070000 || m.volt.dc > 2530000)) break;
   }
   burst_end();
   b.cycles=DWT_CYCLE-t0;
  }
  off(); b.cr=RCC_CR; b.cfgr=RCC_CFGR; barrier();
  b.state=b.error?0xdead:2;
  barrier(); b.last=ticket;
  if(b.error) for(;;){}
 }
}
