/* PB2, single outstanding request. ID? and S? never enable the drive.
 * CRC-16/CCITT-FALSE on all replies and every command except those probes. */
#include "instrument.h"
static Output output;
static const char *boot_fault;
static unsigned captures, rejects, last_id, last_n;
static uint16_t tx_crc;

static uint16_t step(uint16_t crc,unsigned char c) {
    crc^=(uint16_t)c<<8;
    for (unsigned k=0;k<8;k++) crc=(uint16_t)((crc<<1)^((crc&0x8000)?0x1021:0));
    return crc;
}
uint16_t packet_crc(const char *p,unsigned n) {
    uint16_t v=0xffff;
    while (n--) v=step(v,(unsigned char)*p++);
    return v;
}
static int eq(const char *a,const char *b) {
    while (*a && *a==*b) {a++;b++;}
    return *a==*b;
}
static void emit(char c) { tx_crc=step(tx_crc,(unsigned char)c); output(c); }
static void str(const char *s) { while (*s) emit(*s++); }
static void begin(const char *s) { tx_crc=0xffff;str(s); }
static void end(void) {
    output('*');
    for (int i=12;i>=0;i-=4) output("0123456789ABCDEF"[(tx_crc>>i)&15]);
    output('\n');
}
static void field(int32_t value) {
    emit(',');
    unsigned u=(unsigned)value;
    if (value<0) {emit('-');u=0u-u;}
    char d[10]; unsigned n=0;
    do { d[n++]=(char)('0'+u%10);u/=10; }while (u);
    while (n) emit(d[--n]);
}
static void fail(const char *why) {
    ++rejects;
    begin("ERR,");str(why);end();
}
static int number(const char **p,unsigned *out,char sep) {
    const char *s=*p;
    unsigned x=0, digits=0;
    while (*s>='0' && *s<='9') {
        if (++digits>6) return 0;
        x=x*10+(*s++-'0');
    }
    if (!digits || *s!=sep) return 0;
    *p=sep?s+1:s;
    *out=x;
    return 1;
}
static int crc_ok(char *line,unsigned n) {
    if (n<6 || line[n-5]!='*') return 0;
    uint16_t crc=packet_crc(line,n-5);
    for (unsigned i=0;i<4;i++) {
        if (line[n-4+i]!="0123456789ABCDEF"[(crc>>(12-4*i))&15]) return 0;
    }
    line[n-5]=0;
    return 1;
}

static void dispatch(char *line,unsigned n) {
    if (eq(line,"ID?")) {
        begin("PB2,R1B," VERSION);
        field((int32_t)clock_hz()); field(PB_MAX_HZ); field(PB_MAX_MV);
        emit(',');str(boot_fault?boot_fault:(safe_idle()?"READY":"NOT_IDLE"));
        str("," MODE); end(); return;
    }
    if (eq(line,"S?")) {
        begin("S,");str(boot_fault?boot_fault:(safe_idle()?"IDLE":"NOT_IDLE"));
        field((int32_t)captures);field((int32_t)rejects);field((int32_t)last_id);
        end();return;
    }
    if (!crc_ok(line,n)) {fail("CRC");return;}
    if (boot_fault) {fail(boot_fault);return;}
    if (!safe_idle()) {off();boot_fault="NOT_IDLE";fail(boot_fault);return;}
    char kind=*line;
    if (line[1]!=',' || (kind!='M' && kind!='B' && kind!='W')) {fail("COMMAND");return;}
    const char *s=line+2;
    unsigned id,hz,mv;
    if (!number(&s,&id,kind=='W'?0:',') || !id) {fail("FORMAT");return;}
    if (kind=='W') {
        if (id!=last_id || !last_n) {fail("NO_FRAME");return;}
        begin("W");field((int32_t)id);field((int32_t)last_n);
        for (unsigned i=0;i<last_n;i++) {
            field(sample_code(0,i));field(sample_code(1,i));
        }
        end();return;
    }
    if (!number(&s,&hz,',') || !number(&s,&mv,',') || !*s || s[1]) {fail("FORMAT");return;}
    int gain=*s=='A' ? -1 : (*s>='0' && *s<='3' ? *s-'0' : 4);
    if (gain>3 || mv>PB_MAX_MV || (!mv && gain!=0)) {fail("LIMITS");return;}
    if (kind=='B' && (gain!=0 || (hz!=100 && hz!=120 && hz!=200) || mv<100 || mv>200)) {
        fail("BIAS_RANGE");return;
    }
    Timing t;
    if (!timing(&t,hz,mv?mv:100)) {fail("LIMITS");return;}
    t.mv=mv;t.bias=kind=='B';
    last_n=last_id=0;
    Measurement m;
    watchdog_feed();
    led(1);
    const char *err=measure(&t,gain,&m);
    led(0);
    /* Report only after the physical output gate and timers are off. */
    if (err || !safe_idle()) {
        off();
        if (!err || !eq(err,"BIAS")) {boot_fault=err?err:"NOT_IDLE";led(1);}
        fail(err?err:"NOT_IDLE");
        return;
    }
    ++captures; last_id=id;last_n=t.n;
    begin("Z");field((int32_t)id);emit(',');emit(kind);
    field((int32_t)hz);field((int32_t)t.ticks);field((int32_t)t.n);field((int32_t)mv);
    field((int32_t)m.range);field((int32_t)m.flags);
    field(m.volt.re);field(m.volt.im);field(m.current.re);field(m.current.im);
    field(m.volt.dc);field(m.current.dc);
    field(m.volt.low);field(m.volt.high);field(m.current.low);field(m.current.high);
    field((int32_t)t.dac_n);field((int32_t)t.dac_ticks);str(",IDLE");end();
}
void protocol_init(Output fn,const char *fault) {
    output=fn;boot_fault=fault;
    captures=rejects=last_id=last_n=0;
}
void protocol_idle_timeout(Receiver *r) {
    r->reject=1;r->pos=0;
}
void protocol_input(Receiver *r,unsigned byte,int rx_error) {
    if (rx_error) r->reject=1;
    if (byte=='\n') {
        if (r->reject) fail("RX");
        else if (r->pos) {
            if (r->line[r->pos-1]=='\r') --r->pos;
            r->line[r->pos]=0;
            if (r->pos) dispatch(r->line,r->pos);
        }
        r->pos=0;r->reject=0;
    } else if (r->reject || (byte<32 && byte!='\r') || byte>126 ||
               r->pos>=LINE_SIZE-1 || (r->pos && r->line[r->pos-1]=='\r')) {
        r->reject=1;
    } else r->line[r->pos++]=(char)byte;
}
