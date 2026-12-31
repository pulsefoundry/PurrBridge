#ifndef PB_INSTRUMENT_H
#define PB_INSTRUMENT_H
#include "acquire.h"
#define VERSION "2.0.0"
#ifdef PB_RAM
#define MODE "RAM"
#else
#define MODE "FLASH"
#endif
#define LINE_SIZE 60
typedef struct {
    char line[LINE_SIZE];
    unsigned pos, reject;
} Receiver;
typedef void (*Output)(char c);
void protocol_init(Output out, const char *fault);
void protocol_input(Receiver *rx, unsigned byte, int rx_error);
void protocol_idle_timeout(Receiver *rx);
uint16_t packet_crc(const char *data, unsigned len);
void led(int on);
void watchdog_feed(void);
#endif
