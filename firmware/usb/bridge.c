/* PurrBridge R1B, common Cortex-M4 / host reference implementation.
 * Every allowed record has an integer number of periods, so DC cancels
 * without a window. Accumulate in the code domain before the float scaling.
 */
#include "bridge.h"

static const int16_t sin_q15[128] = {
    0,1608,3212,4808,6393,7962,9512,11039,12539,14010,15446,16846,18204,19519,20787,22005,
    23170,24279,25329,26319,27245,28105,28898,29621,30273,30852,31356,31785,32137,32412,32609,32728,
    32767,32728,32609,32412,32137,31785,31356,30852,30273,29621,28898,28105,27245,26319,25329,24279,
    23170,22005,20787,19519,18204,16846,15446,14010,12539,11039,9512,7962,6393,4808,3212,1608,
    0,-1608,-3212,-4808,-6393,-7962,-9512,-11039,-12539,-14010,-15446,-16846,-18204,-19519,-20787,-22005,
    -23170,-24279,-25329,-26319,-27245,-28105,-28898,-29621,-30273,-30852,-31356,-31785,-32137,-32412,-32609,-32728,
    -32767,-32728,-32609,-32412,-32137,-31785,-31356,-30852,-30273,-29621,-28898,-28105,-27245,-26319,-25329,-24279,
    -23170,-22005,-20787,-19519,-18204,-16846,-15446,-14010,-12539,-11039,-9512,-7962,-6393,-4808,-3212,-1608
};

int timing(Timing *t, uint32_t hz, uint32_t mv) {
    if (hz < 100 || hz > PB_MAX_HZ || mv < 100 || mv > PB_MAX_MV) return 0;
    t->bias=0;
    /* Keep the tested baseband timer ratios, including the two 1 kHz
       sample clocks. At higher frequencies use the faster clock directly. */
    const uint32_t base=hz<=1000 ? 8000000u : PB_CLOCK;
    const uint32_t scale=PB_CLOCK/base;
    const uint32_t min_adc=100;
    const uint32_t min_dac=hz<=1000 ? 80 : 100;
    uint32_t n=hz<=500 ? 128 : hz<=1000 ? 64 : hz<=5000 ? 128 : hz<=10000 ? 64 : 32;
    t->n = n;
    t->hz = hz;
    t->mv = mv;
    /* Search nearby timer periods. A and D share a clock, not a trigger.
       N*A = M*D makes one exact stimulus period in either domain.
       M = b*q, where b divides N, q is odd and q divides A. N/b >= 8
       spreads the ADC samples across the DAC hold interval. */
    const uint32_t p=hz*n;
    int center=(int)((base+p/2)/p);
    for (int shift=0;shift<=64;shift++) {
        unsigned best=0xffffffffu, chosen=0, adc=0;
        for (int s=1;s>=-1;s-=2) {
            int test=center+s*shift;
            if (test<(int)min_adc) continue;
            unsigned a=(unsigned)test;
            unsigned err=a*p>base?a*p-base:base-a*p;
            unsigned lim=(n*a)/min_dac;
            if (lim>PB_MAX_DAC) lim=PB_MAX_DAC;
            for (unsigned b=4;b<=n/8;b*=2) {
                /* DAC settling time and DMA bandwidth determine the lower bound. */
                unsigned lo=(a*n+1280*b-1)/(1280*b);
                if (lo<5) lo=5;
                for (unsigned q=((lim/b-1)|1u);q>=lo;q-=2) {
                    if (a%q) continue;
                    unsigned m=q*b;
                    if (err<best || (err==best && m>chosen)) {
                        best=err;
                        chosen=m;
                        adc=a;
                    }
                    break;
                }
            }
            if (!shift) break;
        }
        if (chosen) {
            t->ticks=adc*scale;
            t->dac_n=chosen;
            t->dac_ticks=(adc*n/chosen)*scale;
            return 1;
        }
    }
    return 0;
}
static int32_t nearest(float v) { return (int32_t)(v>=0 ? v+0.5f : v-0.5f); }

void sine_codes(const Timing *t, uint16_t *lut) {
    /* The first DMA request supplies sample 1. */
    const int center=t->bias ? (int)PB_BIAS_CODE : 2048;
    float scale = (float)t->mv * (1.41421356237f * 4096.f / (3300.f * 32767.f));
    float step=1.f/(float)t->dac_n;
    for (unsigned j=0;j<t->dac_n/2;j++) {
        unsigned pos=(j+1)*128;
        unsigned idx=pos/t->dac_n;
        float frac=(float)(pos-idx*t->dac_n)*step;
        float value=(float)sin_q15[idx]+frac*(float)(sin_q15[idx+1]-sin_q15[idx]);
        int32_t q=nearest(scale*value);
        lut[j]=(uint16_t)(center+q);
        lut[j+t->dac_n/2]=(uint16_t)(center-q);
    }
}

void demodulate(const volatile uint16_t *buf, uint32_t n, Channel *out) {
    int32_t sum=0, low=4095, high=0;
    float re=0.f, im=0.f;
    for (unsigned p=0;p<n;p++) {
        int32_t phase_sum=0;
        for (unsigned j=p;j<PB_FRAME;j+=n) {
            int32_t v=buf[j];
            phase_sum+=v;
            if (v<low) low=v;
            if (v>high) high=v;
        }
        sum+=phase_sum;
        int32_t centered=phase_sum-2048*(int32_t)(PB_FRAME/n);
        unsigned idx=p*(128/n);
        re+=(float)centered*(float)sin_q15[(idx+32)&127];
        im-=(float)centered*(float)sin_q15[idx];
    }
    const float uv_per_code=(float)PB_FS_UV/4096.f;
    const float scalar=(2.f*uv_per_code)/(PB_FRAME*32767.f);
    out->re=nearest(re*scalar);
    out->im=nearest(im*scalar);
    out->dc=nearest((float)sum*(uv_per_code/PB_FRAME));
    out->low=nearest((float)low*uv_per_code);
    out->high=nearest((float)high*uv_per_code);
}
static float peak2(const Channel *ch) {
    return (float)ch->re*(float)ch->re+(float)ch->im*(float)ch->im;
}
static int clipped(const Channel *ch) {
    return ch->low<120000 || ch->high>PB_FS_UV-120000;
}
uint32_t health(const Channel *v,const Channel *i) {
    return (clipped(v)?V_CLIP:0) | (clipped(i)?I_CLIP:0) |
           (peak2(v)<4000.f*4000.f?V_LOW:0) | (peak2(i)<4000.f*4000.f?I_LOW:0);
}
uint32_t suggest_range(uint32_t g,const Channel *i) {
    /* Approximate low-frequency effective feedback R including Ron and R30.
       A frequency correction is applied when computing Z on the PC. */
    const float rf[4]={103.59f,993.73f,9093.97f,100000.f};
    if (g>=3 || clipped(i)) return g;
    float q=peak2(i);
    unsigned choice=g;
    for (unsigned j=g+1;j<4 && j<=g+2;j++) {
        float limit=1080000.f*rf[g]/rf[j];
        if (q<=limit*limit) choice=j;
    }
    return choice;
}

const char *range_run(const Timing *t, int requested, Measurement *out, Capture capture) {
    unsigned g=requested<0?0:(unsigned)requested;
    int backing=0;
    for (unsigned j=0;j<7;j++) {
        const char *err=capture(t,g,out);
        if (err || requested>=0) return err;
        if ((out->flags&I_CLIP) && g) { --g; backing=1; continue; }
        if (backing || (out->flags&V_CLIP)) return 0;
        unsigned next=suggest_range(g,&out->current);
        if (next==g) return 0;
        g=next;
    }
    return "RANGE";
}
