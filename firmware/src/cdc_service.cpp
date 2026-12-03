#include "gateway.h"
#include "tusb.h"
#include <string.h>

// CDC0: transparent ASCII service channel. Lines (CR or LF terminated) go to the
// drive unchanged; the original reply (echo, text, prompt) is returned.
static char line[CMD_MAX];
static uint16_t len = 0;
static char prev = 0;

void service_write(const char *s, uint16_t n)
{
    if (!tud_cdc_n_connected(0))
        return;
    while (n)
    {
        uint32_t room = tud_cdc_n_write_available(0);
        if (!room)
        {
            tud_task();
            room = tud_cdc_n_write_available(0);
            if (!room)
                return;  // never block autonomous processing on a stalled host
        }
        uint32_t k = n < room ? n : room;
        tud_cdc_n_write(0, s, k);
        s += k;
        n -= (uint16_t)k;
    }
    tud_cdc_n_write_flush(0);
}

static void reply(const char *s) { service_write(s, (uint16_t)strlen(s)); }

void cdc_service_poll()
{
    while (tud_cdc_n_available(0))
    {
        char c = (char)tud_cdc_n_read_char(0);
        if (c == '\n' && prev == '\r')
        {
            prev = c;
            continue;
        }
        prev = c;
        if (c == '\r' || c == '\n')
        {
            line[len] = 0;
            if (len > 0 && !gw.service_line(line))
                reply("ASG: busy (queue full)\r\n");
            len = 0;
        }
        else if (len < CMD_MAX - 1)
            line[len++] = c;
    }
}
