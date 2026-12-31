/* Compile the actual packet handler and signal processing on a host. */
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "instrument.h"

static int idle=1, light, busy, fail_next;
static unsigned calls, gain_seen;
static char reply[4096];
static size_t offset;
static Receiver receiver;
static uint16_t codes[PB_FRAME];
uint32_t clock_hz(void) {return PB_CLOCK;}
void watchdog_feed(void) {}
void led(int on) {light=on;}
void off(void) {idle=1;}
int safe_idle(void) {return idle;}
uint16_t sample_code(unsigned chan,unsigned k) {return chan?2024:codes[k];}
static void output(char c) {
    assert(!busy && offset<sizeof(reply)-1);
    reply[offset++]=c;
}
const char *measure(const Timing *t,int g,Measurement *m) {
    assert(light && idle);
    busy=1;
    calls++;
    assert(t->mv<=300 && (!t->bias || (t->mv<=200 && g==0)));
    assert(t->n*t->ticks==t->dac_n*t->dac_ticks);
    m->range=g<0?1:g; gain_seen=m->range;
    m->flags=t->mv?0:12;
    m->volt=(Channel){300000,-2000,1650000,1350000,1950000};
    m->current=(Channel){-150000,1000,1650000,1500000,1800000};
    busy=0;
    if (fail_next) {fail_next=0;return "DMA";}
    return 0;
}
static const char *send(const char *s,int protect) {
    char cmd[256];
    if (protect) snprintf(cmd,sizeof(cmd),"%s*%04X\n",s,packet_crc(s,(unsigned)strlen(s)));
    else snprintf(cmd,sizeof(cmd),"%s\n",s);
    offset=0;
    for (unsigned i=0;cmd[i];i++) protocol_input(&receiver,(unsigned char)cmd[i],0);
    reply[offset]=0;
    assert(offset>=7 && reply[offset-1]=='\n' && reply[offset-6]=='*');
    assert(strtoul(reply+offset-5,0,16)==packet_crc(reply,(unsigned)offset-6));
    reply[offset-6]=0;
    return reply;
}
static void test_wire(void) {
    protocol_init(output,NULL);
    assert(packet_crc("123456789",9)==0x29b1);
    assert(strstr(send("ID?\r",0),",READY,"));
    assert(!strcmp(send("S?",0),"S,IDLE,0,0,0"));
    assert(!strcmp(send("M,9,1000,300,A*0000",0),"ERR,CRC"));
    const char *bad[]={"M,0,1000,200,A","M,32,1000,0,A","M,32,1000,50,A",
        "M,9,1000,301,1","M,8,99,100,2","M,9,20001,200,0","M,4,200,100,4",
        "B,4,201,200,0","B,4,100,300,0","B,4,100,100,A","B,4,120,100,1",
        "Q,5","W,1","M,1000000,1000,100,3","M,8,1000,100,00","M,4, 120,200,A"};
    for (unsigned i=0;i<sizeof(bad)/sizeof(bad[0]);i++)
        assert(!strncmp(send(bad[i],1),"ERR,",4));
    protocol_input(&receiver,'M',0); protocol_idle_timeout(&receiver);
    assert(!strcmp(send("M,9,1000,300,A",1),"ERR,RX"));
    protocol_input(&receiver,0,1);
    assert(!strcmp(send("M,9,1000,300,A",1),"ERR,RX"));
    assert(!strcmp(send("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",1),"ERR,RX"));
    assert(!calls);
    assert(strstr(send("M,9,1000,300,A",1),"Z,9,M,1000,")==reply && calls==1 && gain_seen==1);
    assert(!strncmp(send("W,9",1),"W,9,64,",7));
    assert(!strcmp(send("W,8",1),"ERR,NO_FRAME"));
    assert(strstr(send("M,10,1000,0,0",1),",64,0,0,12,"));
    assert(strstr(send("B,11,120,200,0",1),"Z,11,B,120,")==reply);
    fail_next=1;
    assert(!strcmp(send("M,12,500,200,2",1),"ERR,DMA"));
    assert(!strcmp(send("M,13,500,200,2",1),"ERR,DMA"));
    assert(calls==4 && idle && light);
    protocol_init(output,"HSE");
    assert(strstr(send("ID?",0),",HSE,"));
    assert(!strcmp(send("M,1,100,100,0",1),"ERR,HSE") && calls==4);
}
static void test_clock(void) {
    double worst=0;unsigned worst_hz=0;
    uint16_t lut[PB_MAX_DAC];
    for (unsigned hz=100;hz<=PB_MAX_HZ;hz++) {
        Timing t;
        assert(timing(&t,hz,300));
        assert(t.dac_n>=20 && t.dac_n<=PB_MAX_DAC && t.dac_n%2==0);
        assert(t.n*t.ticks==t.dac_ticks*t.dac_n && t.dac_ticks<=65536);
        assert(PB_FRAME%t.n==0 && t.ticks>=100 && t.dac_ticks>=80);
        double f=(double)PB_CLOCK/(t.n*t.ticks);
        double error=fabs(f/hz-1);
        assert(error<=0.03);
        if(error>worst){worst=error;worst_hz=hz;}
        sine_codes(&t,lut);
        for(unsigned j=0;j<t.dac_n/2;j++) {
            assert(lut[j]+lut[j+t.dac_n/2]==4096 && lut[j]<=2575 && lut[j]>=1521);
        }
        if(hz==100 || hz==120 || hz==200){
            t.mv=200;t.bias=1;sine_codes(&t,lut);
            for(unsigned j=0;j<t.dac_n;j++)assert(lut[j]>=2130 && lut[j]<=2834);
        }
    }
    for(unsigned n=32;n<=128;n*=2) {
        for(unsigned k=0;k<PB_FRAME;++k)
            codes[k]=(uint16_t)lrint(2048+700*cos(6.283185307179586*k/n+0.3));
        Channel c;
        demodulate(codes,n,&c);
        assert(fabs(c.re-700.0*cos(.3)*PB_FS_UV/4096)<350);
        assert(fabs(c.im-700.0*sin(.3)*PB_FS_UV/4096)<350);
        assert(c.dc==1650000);
    }
    printf("%u clock plans pass, worst deviation %.4f%% near %u Hz\n",PB_MAX_HZ-99,worst*100,worst_hz);
}
static int scenario;
static unsigned path;
static const char *mock_capture(const Timing *t,unsigned g,Measurement *m) {
    assert(t->hz==1000 && g<=3);
    path=path*10+g+1;
    m->range=g;
    m->volt=(Channel){300000,0,1650000,1350000,1950000};
    m->current=(Channel){300,0,1650000,1649700,1650300};
    if (scenario==1 && g==3) m->current.high=3270000;
    if (scenario==2 && g>=1) m->current.low=110000;
    if (scenario==3) m->current.re=800000;
    if (scenario==4) m->volt.low=100000;
    if (scenario==5) return "ADC_SYNC";
    m->flags=health(&m->volt,&m->current);
    return 0;
}
static void test_ranges(void) {
    Timing t;
    assert(timing(&t,1000,100));
    Measurement m;
    const unsigned expected[]={134,1343,1321,1,1};
    for (scenario=0;scenario<5;scenario++) {
        path=0;
        assert(!range_run(&t,-1,&m,mock_capture));
        assert(path==expected[scenario]);
    }
    assert((m.flags&V_CLIP)!=0);
    scenario=0;
    path=0;
    assert(!range_run(&t,2,&m,mock_capture) && path==3 && m.range==2);
    scenario=5;path=0;
    assert(!strcmp(range_run(&t,-1,&m,mock_capture),"ADC_SYNC") && path==1);
    protocol_init(output,NULL);
    const unsigned before=calls;
    idle=0;
    assert(!strcmp(send("M,10,1000,100,A",1),"ERR,NOT_IDLE") && idle && calls==before);
    assert(!strcmp(send("M,11,1000,100,A",1),"ERR,NOT_IDLE") && calls==before);
}
int main(void) {
    test_clock();test_wire();test_ranges();puts("PB2 packet, waveform and fault handling OK");
    return 0;
}
