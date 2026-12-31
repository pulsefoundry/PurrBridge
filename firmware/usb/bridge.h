#ifndef PURRBRIDGE_H
#define PURRBRIDGE_H
#include <stdint.h>
/* R1B, HSE = 8 MHz. The low-speed build is for diagnosis. */
#ifdef PB_DIRECT
#define PB_CLOCK 8000000u
#define PB_MAX_HZ 1000u
#else
#define PB_CLOCK 64000000u
#define PB_MAX_HZ 20000u
#endif
#define PB_MAX_MV 300u
#define PB_BIAS_CODE 2482u
#define PB_FRAME 1024u
#define PB_MAX_DAC 1024u
#define PB_FS_UV 3300000
enum { V_CLIP=1, I_CLIP=2, V_LOW=4, I_LOW=8 };

typedef struct {
    int32_t re, im, dc, low, high;   /* microvolts, peak phasors */
} Channel;
typedef struct {
    uint32_t dac_n, dac_ticks;
    uint32_t hz, mv, n, ticks;       /* requested Hz and mV RMS, samples per cycle, period in HCLK ticks */
    uint32_t bias;                 /* set only by the explicit polarized mode */
} Timing;
typedef struct {
    Channel volt, current;            /* ADC1 after gain of two; ADC2 at inverting TIA output */
    uint32_t range, flags;
} Measurement;

int timing(Timing *t, uint32_t hz, uint32_t mv);
void sine_codes(const Timing *t, uint16_t *lut);
void demodulate(const volatile uint16_t *buf, uint32_t n, Channel *out);
uint32_t health(const Channel *v, const Channel *i);
/* Predict an upward step. The caller backs off if the trial actually clips. */
uint32_t suggest_range(uint32_t g, const Channel *i);
typedef const char *(*Capture)(const Timing *, unsigned, Measurement *);
const char *range_run(const Timing *t, int requested, Measurement *out, Capture capture);
#endif
