/* Read fixed-size, little-endian frames from the offline test driver. */
#include <stdio.h>
#include "bridge.h"

static int read16(uint16_t *out) {
    int lo=getchar(),hi=getchar();
    if (lo==EOF || hi==EOF) return 0;
    *out=(uint16_t)(lo | hi<<8);
    return 1;
}

int main(void) {
    uint16_t a[PB_FRAME],n;
    while (read16(&n)) {
        if (n!=32 && n!=64 && n!=128) return 1;
        Channel channels[2];
        for (unsigned k=0;k<2;k++) {
            for (unsigned j=0;j<PB_FRAME;j++) {
                if (!read16(&a[j]) || a[j]>4095) return 2;
            }
            demodulate(a,n,&channels[k]);
            const Channel *p=&channels[k];
            printf("%d %d %d %d %d ",p->re,p->im,p->dc,p->low,p->high);
        }
        printf("%u\n",health(channels,channels+1));
    }
    return ferror(stdin) || ferror(stdout);
}
