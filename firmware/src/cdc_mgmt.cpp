#include "gateway.h"
#include "tusb.h"
#include "pico/bootrom.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

// CDC1: NDJSON management/telemetry, protocol version 1.
// Request : {"v":1,"id":<n>,"cmd":"<name>", ...}
// Response: {"v":1,"id":<n>,"ts":<ms>,"ok":true|false, ...}
// Event   : {"v":1,"ts":<ms>,"evt":"<name>", ...}

static char buf[384];
static uint16_t blen = 0;

static void emit(const char *s)
{
    if (!tud_cdc_n_connected(1))
        return;
    uint16_t n = (uint16_t)strlen(s);
    if (tud_cdc_n_write_available(1) < (uint32_t)n + 1)
        return;  // drop instead of blocking when the host does not read
    tud_cdc_n_write(1, s, n);
    tud_cdc_n_write_char(1, '\n');
    tud_cdc_n_write_flush(1);
}

static void jesc(char *dst, size_t n, const char *src, size_t slen)
{
    size_t o = 0;
    for (size_t i = 0; i < slen && o + 7 < n; i++)
    {
        unsigned char c = (unsigned char)src[i];
        if (c == '"' || c == '\\')
        {
            dst[o++] = '\\';
            dst[o++] = (char)c;
        }
        else if (c < 0x20 || c >= 0x7F)
            o += snprintf(dst + o, n - o, "\\u%04x", c);
        else
            dst[o++] = (char)c;
    }
    dst[o] = 0;
}

static const char *status_name(Status s)
{
    switch (s)
    {
    case Status::Ok: return "ok";
    case Status::Timeout: return "timeout";
    case Status::SelectFailed: return "select_failed";
    case Status::Stale: return "stale";
    default: return "overflow";
    }
}

static const char *src_name(Src s) { return s == Src::Gpio ? "gpio" : (s == Src::Service ? "service" : "poll"); }

void mgmt_emit_result(const Result &r, const char *note)
{
    (void)note;
    if (!tud_cdc_n_connected(1))
        return;
    static char cmd[2 * CMD_MAX], body[2 * 160 + 8], out[2 * CMD_MAX + 2 * 160 + 160];
    jesc(cmd, sizeof cmd, r.cmd, strlen(r.cmd));
    size_t bl = r.body_len < 160 ? r.body_len : 160;
    jesc(body, sizeof body, r.raw + r.body_off, bl);
    snprintf(out, sizeof out,
             "{\"v\":1,\"ts\":%lu,\"evt\":\"cmd_result\",\"src\":\"%s\",\"addr\":%d,\"cmd\":\"%s\",\"status\":\"%s\",\"drive_error\":%s,\"body\":\"%s\"}",
             (unsigned long)now_ms_u(), src_name(r.src), r.addr, cmd, status_name(r.status), r.bell ? "true" : "false", body);
    emit(out);
}

void mgmt_emit_event(const char *event, int addr, const char *detail)
{
    char out[160];
    snprintf(out, sizeof out, "{\"v\":1,\"ts\":%lu,\"evt\":\"%s\",\"addr\":%d,\"detail\":\"%s\"}",
             (unsigned long)now_ms_u(), event, addr, detail);
    emit(out);
}

static bool jstr(const char *l, const char *key, char *out, size_t n)
{
    char pat[24];
    snprintf(pat, sizeof pat, "\"%s\"", key);
    const char *p = strstr(l, pat);
    if (!p)
        return false;
    p = strchr(p + strlen(pat), ':');
    if (!p)
        return false;
    p++;
    while (*p == ' ')
        p++;
    if (*p != '"')
        return false;
    p++;
    size_t o = 0;
    while (*p && *p != '"' && o + 1 < n)
        out[o++] = *p++;
    out[o] = 0;
    return true;
}

static bool jint(const char *l, const char *key, long *v)
{
    char pat[24];
    snprintf(pat, sizeof pat, "\"%s\"", key);
    const char *p = strstr(l, pat);
    if (!p)
        return false;
    p = strchr(p + strlen(pat), ':');
    if (!p)
        return false;
    p++;
    while (*p == ' ')
        p++;
    if (*p != '-' && (*p < '0' || *p > '9'))
        return false;
    *v = strtol(p, nullptr, 10);
    return true;
}

static bool jbool(const char *l, const char *key, bool *v)
{
    char pat[24];
    snprintf(pat, sizeof pat, "\"%s\"", key);
    const char *p = strstr(l, pat);
    if (!p)
        return false;
    p = strchr(p + strlen(pat), ':');
    if (!p)
        return false;
    p++;
    while (*p == ' ')
        p++;
    if (strncmp(p, "true", 4) == 0)
        *v = true;
    else if (strncmp(p, "false", 5) == 0)
        *v = false;
    else
        return false;
    return true;
}

static void respond(long id, bool ok, const char *extra)
{
    char out[1200];
    snprintf(out, sizeof out, "{\"v\":1,\"id\":%ld,\"ts\":%lu,\"ok\":%s%s%s}", id, (unsigned long)now_ms_u(),
             ok ? "true" : "false", extra && *extra ? "," : "", extra ? extra : "");
    emit(out);
}

static void err(long id, const char *msg)
{
    char x[96];
    snprintf(x, sizeof x, "\"error\":\"%s\"", msg);
    respond(id, false, x);
}

static void handle(const char *l)
{
    long id = 0;
    jint(l, "id", &id);
    long v = 0;
    if (jint(l, "v", &v) && v != ASG_PROTO_VERSION)
    {
        err(id, "unsupported_protocol_version");
        return;
    }
    char cmd[24];
    if (!jstr(l, "cmd", cmd, sizeof cmd))
    {
        err(id, "missing_cmd");
        return;
    }
    char x[1100];

    if (!strcmp(cmd, "hello"))
    {
        snprintf(x, sizeof x, "\"fw\":\"%s\",\"proto\":%d,\"uptime_ms\":%lu", ASG_VERSION, ASG_PROTO_VERSION,
                 (unsigned long)now_ms_u());
        respond(id, true, x);
    }
    else if (!strcmp(cmd, "bootloader"))
    {
        // Firmware update only: reboot into the BOOTSEL USB mass storage. Drives are not touched.
        respond(id, true, "\"rebooting\":\"bootsel\"");
        uint32_t t0 = now_ms_u();
        while (now_ms_u() - t0 < 150)
            tud_task();
        reset_usb_boot(0, 0);
    }
    else if (!strcmp(cmd, "status"))
    {
        const RsStats &s = gw.rs.stats;
        int o = snprintf(x, sizeof x,
                         "\"gpio_enable\":%d,\"gpio_reset\":%d,\"exclusive\":%s,\"poll_ms\":%lu,\"queue\":%d,"
                         "\"stats\":{\"tx\":%lu,\"rx\":%lu,\"timeouts\":%lu,\"overflows\":%lu,\"stale\":%lu,\"queue_full\":%lu},\"drives\":[",
                         gw.gpio_enable_req(), gw.gpio_reset_req(), gw.exclusive ? "true" : "false",
                         (unsigned long)gw.poll_ms, gw.rs.pending(), (unsigned long)s.tx_lines, (unsigned long)s.rx_complete,
                         (unsigned long)s.timeouts, (unsigned long)s.overflows, (unsigned long)s.dropped_stale,
                         (unsigned long)s.queue_full);
        for (int i = 0; i < gw.ndrives && o < (int)sizeof x - 200; i++)
        {
            Drive &d = gw.drives[i];
            char ds[40];
            jesc(ds, sizeof ds, d.drvstat, strlen(d.drvstat));
            o += snprintf(x + o, sizeof x - o,
                          "%s{\"addr\":%d,\"enabled\":%s,\"comm_ok\":%s,\"active\":%d,\"ready\":%d,\"remote\":%d,"
                          "\"errors\":%d,\"drvstat\":\"%s\",\"phase\":\"%s\",\"timeouts\":%lu}",
                          i ? "," : "", d.addr, d.enabled ? "true" : "false", d.comm_ok ? "true" : "false", d.active,
                          d.ready, d.remote, d.has_errors, ds, d.gpio_phase, (unsigned long)d.timeouts);
        }
        snprintf(x + o, sizeof x - o, "]");
        respond(id, true, x);
    }
    else if (!strcmp(cmd, "drives"))
    {
        int o = snprintf(x, sizeof x, "\"drives\":[");
        for (int i = 0; i < gw.ndrives; i++)
        {
            Drive &d = gw.drives[i];
            o += snprintf(x + o, sizeof x - o,
                          "%s{\"addr\":%d,\"role\":\"%s\",\"name\":\"%s\",\"enabled\":%s,\"timeout_ms\":%u,\"order\":%u}",
                          i ? "," : "", d.addr, d.role, d.name, d.enabled ? "true" : "false", d.timeout_ms, d.order);
        }
        snprintf(x + o, sizeof x - o, "]");
        respond(id, true, x);
    }
    else if (!strcmp(cmd, "drive_set"))
    {
        // Registry change only; it never sends EN, DIS or RESET. RAM only (flash persistence not implemented yet).
        long addr;
        if (!jint(l, "addr", &addr) || addr < 0 || addr > 99)
        {
            err(id, "bad_addr");
            return;
        }
        int i = gw.find_drive((int)addr);
        if (i < 0)
        {
            if (gw.ndrives >= MAX_DRIVES)
            {
                err(id, "registry_full");
                return;
            }
            i = gw.ndrives++;
            Drive &n = gw.drives[i];
            memset(&n, 0, sizeof n);
            n.addr = (uint8_t)addr;
            strcpy(n.role, "SLAVE");
            snprintf(n.name, sizeof n.name, "Drive%ld", addr);
            n.timeout_ms = DEFAULT_TIMEOUT_MS;
            n.order = (uint8_t)i;
            n.active = n.ready = n.remote = n.has_errors = -1;
            strcpy(n.gpio_phase, "idle");
        }
        Drive &d = gw.drives[i];
        bool b;
        long n;
        char s[16];
        if (jbool(l, "enabled", &b))
            d.enabled = b;
        if (jint(l, "order", &n) && n >= 0 && n < 255)
            d.order = (uint8_t)n;
        if (jint(l, "timeout_ms", &n) && n >= 100 && n <= 10000)
            d.timeout_ms = (uint16_t)n;
        if (jstr(l, "name", s, sizeof s))
            strncpy(d.name, s, sizeof d.name - 1);
        if (jstr(l, "role", s, sizeof s) && (!strcmp(s, "MASTER") || !strcmp(s, "SLAVE")))
            strcpy(d.role, s);
        respond(id, true, "");
    }
    else if (!strcmp(cmd, "poll_set"))
    {
        long n;
        if (!jint(l, "interval_ms", &n) || (n != 0 && (n < 100 || n > 60000)))
        {
            err(id, "bad_interval");
            return;
        }
        gw.poll_ms = (uint32_t)n;
        respond(id, true, "");
    }
    else if (!strcmp(cmd, "service_exclusive"))
    {
        bool on;
        if (!jbool(l, "on", &on))
        {
            err(id, "missing_on");
            return;
        }
        gw.exclusive = on;  // pauses telemetry only; GPIO requests are still executed
        respond(id, true, "");
    }
    else
        err(id, "unknown_cmd");
}

void cdc_mgmt_poll()
{
    while (tud_cdc_n_available(1))
    {
        char c = (char)tud_cdc_n_read_char(1);
        if (c == '\n' || c == '\r')
        {
            if (blen)
            {
                buf[blen] = 0;
                handle(buf);
            }
            blen = 0;
        }
        else if (blen < sizeof buf - 1)
            buf[blen++] = c;
        else
            blen = 0;  // overlong line is discarded
    }
}
