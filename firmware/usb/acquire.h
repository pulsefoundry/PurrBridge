#ifndef PB_ACQUIRE_H
#define PB_ACQUIRE_H
#include "bridge.h"
const char *platform_start(void);
uint32_t clock_hz(void);
int safe_idle(void);
void off(void);
const char *measure(const Timing *t, int requested, Measurement *out);
uint16_t sample_code(unsigned channel, unsigned k);
#endif
