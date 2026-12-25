#ifndef PB_ACQUIRE_H
#define PB_ACQUIRE_H
#include "bridge.h"
const char *platform_start(void);
const char *clock_name(void);
const char *burst_start(const Timing *t);
void burst_end(void);
const char *measure(const Timing *t, int requested, Measurement *out);
uint16_t sample_code(unsigned channel, unsigned k);
uintptr_t frame_ptr(unsigned ch);
#endif
