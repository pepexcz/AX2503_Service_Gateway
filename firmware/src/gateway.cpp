#include "gateway.h"
#include "pico/stdlib.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

Gateway gw;

uint32_t now_ms_u() { return to_ms_since_boot(get_absolute_time()); }

static void rs_cb(const Result &r, void *) { gw.on_result(r); }

static void set_drive(Drive &d, uint8_t addr, const char *role, const char *name, bool en, uint8_t order)
{
    memset(&d, 0, sizeof d);
    d.addr = addr;
    strncpy(d.role, role, sizeof d.role - 1);
    strncpy(d.name, name, sizeof d.name - 1);
    d.enabled = en;
    d.timeout_ms = DEFAULT_TIMEOUT_MS;
    d.order = order;
    d.active = d.ready = d.remote = d.has_errors = -1;
    strcpy(d.gpio_phase, "idle");
}

void Gateway::init()
{
    // Default registry: only Drive 5 active; 6 and 7 prepared but disabled.
    set_drive(drives[0], 7, "MASTER", "Drive7", false, 0);
    set_drive(drives[1], 6, "SLAVE", "Drive6", false, 1);
    set_drive(drives[2], 5, "SLAVE", "Drive5", true, 2);
    ndrives = 3;

    gpio_init(PIN_ENABLE);
    gpio_set_dir(PIN_ENABLE, GPIO_IN);
    gpio_pull_down(PIN_ENABLE);  // unconnected input = no enable
    gpio_init(PIN_RESET);
    gpio_set_dir(PIN_RESET, GPIO_IN);
    gpio_pull_down(PIN_RESET);

    // The current level at boot is the baseline: no edge, hence no unsolicited EN/DIS/RESET.
    uint32_t t = now_ms_u();
    en_ = {gpio_get(PIN_ENABLE), gpio_get(PIN_ENABLE), t};
    rst_ = {gpio_get(PIN_RESET), gpio_get(PIN_RESET), t};

    rs.init(rs_cb, nullptr);
    last_poll_ms_ = t;
}

int Gateway::find_drive(int addr)
{
    for (int i = 0; i < ndrives; i++)
        if (drives[i].addr == addr)
            return i;
    return -1;
}

void Gateway::sorted(int *idx, int &n)
{
    n = 0;
    for (int i = 0; i < ndrives; i++)
        if (drives[i].enabled)
            idx[n++] = i;
    for (int a = 1; a < n; a++)
        for (int b = a; b > 0 && drives[idx[b]].order < drives[idx[b - 1]].order; b--)
        {
            int t = idx[b];
            idx[b] = idx[b - 1];
            idx[b - 1] = t;
        }
}

void Gateway::sample(unsigned pin, PinFilter &f, bool &edge, bool &level)
{
    bool v = gpio_get(pin);
    uint32_t t = now_ms_u();
    edge = false;
    if (v != f.raw)
    {
        f.raw = v;
        f.since = t;
    }
    else if (v != f.stable && t - f.since >= debounce_ms)
    {
        f.stable = v;
        edge = true;
    }
    level = f.stable;
}

void Gateway::on_enable_edge(bool level)
{
    int idx[MAX_DRIVES], n;
    sorted(idx, n);
    // A newer request supersedes queued, not yet started opposite requests.
    rs.cancel_pending(Src::Gpio, level ? "DIS" : "EN");
    mgmt_emit_event(level ? "gpio_enable_request" : "gpio_disable_request", -1, "");
    for (int k = 0; k < n; k++)
    {
        Drive &d = drives[idx[k]];
        bool ok = rs.enqueue(Src::Gpio, level ? 3 : 1, d.addr, level ? "EN" : "DIS", d.timeout_ms);
        // The ACTIVE read-back is what confirms the power stage state.
        ok = ok && rs.enqueue(Src::Gpio, level ? 3 : 1, d.addr, "ACTIVE", d.timeout_ms);
        strcpy(d.gpio_phase, ok ? "queued" : "queue_full");
    }
}

void Gateway::on_reset_edge()
{
    if (en_.stable)
    {
        mgmt_emit_event("gpio_reset_ignored", -1, "enable request active");
        return;
    }
    int idx[MAX_DRIVES], n;
    sorted(idx, n);
    mgmt_emit_event("gpio_reset_request", -1, "");
    for (int k = 0; k < n; k++)
    {
        Drive &d = drives[idx[k]];
        // CLRFAULT syntax for firmware 6.68 is not verified; no EN follows a reset.
        rs.enqueue(Src::Gpio, 2, d.addr, "CLRFAULT", d.timeout_ms);
        strcpy(d.gpio_phase, "reset_queued");
    }
}

static const char *const POLL_CMDS[] = {"ACTIVE", "READY", "REMOTE", "DRVSTAT", "ERRCODE"};
#define N_POLL_CMDS 5

void Gateway::schedule_poll()
{
    if (exclusive || poll_ms == 0 || !rs.idle() || rs.pending() > 0)
        return;
    uint32_t t = now_ms_u();
    if (t - last_poll_ms_ < poll_ms)
        return;
    last_poll_ms_ = t;
    for (int tries = 0; tries < ndrives; tries++)
    {
        Drive &d = drives[poll_drive_ % ndrives];
        if (d.enabled)
        {
            rs.enqueue(Src::Poll, 5, d.addr, POLL_CMDS[poll_cmd_], d.timeout_ms);
            if (++poll_cmd_ >= N_POLL_CMDS)
            {
                poll_cmd_ = 0;
                poll_drive_++;
            }
            return;
        }
        poll_drive_++;
    }
}

void Gateway::poll()
{
    bool edge, level;
    sample(PIN_ENABLE, en_, edge, level);
    if (edge)
        on_enable_edge(level);
    sample(PIN_RESET, rst_, edge, level);
    if (edge && level)
        on_reset_edge();
    rs.poll();
    schedule_poll();
}

bool Gateway::service_line(const char *line)
{
    return rs.enqueue(Src::Service, 4, -1, line, 2000);
}

static void copy_body(char *dst, size_t n, const Result &r)
{
    size_t l = r.body_len < n - 1 ? r.body_len : n - 1;
    memcpy(dst, r.raw + r.body_off, l);
    dst[l] = 0;
}

void Gateway::on_result(const Result &r)
{
    if (r.src == Src::Service)
    {
        char note[40];
        if (r.status == Status::Ok)
            service_write(r.raw, r.rawlen);
        else
        {
            snprintf(note, sizeof note, "\r\nASG: no complete reply (status %d)\r\n", (int)r.status);
            service_write(r.raw, r.rawlen);
            service_write(note, (uint16_t)strlen(note));
        }
        mgmt_emit_result(r, nullptr);
        return;
    }

    int i = find_drive(r.addr);
    if (i < 0)
        return;
    Drive &d = drives[i];
    const char *note = nullptr;

    if (r.status == Status::Ok)
    {
        d.comm_ok = true;
        d.last_ok_ms = now_ms_u();
        char body[RX_BUF_SIZE];
        copy_body(body, sizeof body, r);
        if (strcmp(r.cmd, "ACTIVE") == 0)
            d.active = body[0] == '1' ? 1 : (body[0] == '0' ? 0 : -1);
        else if (strcmp(r.cmd, "READY") == 0)
            d.ready = body[0] == '1' ? 1 : (body[0] == '0' ? 0 : -1);
        else if (strcmp(r.cmd, "REMOTE") == 0)
            d.remote = body[0] == '1' ? 1 : (body[0] == '0' ? 0 : -1);
        else if (strcmp(r.cmd, "DRVSTAT") == 0)
            strncpy(d.drvstat, body, sizeof d.drvstat - 1);
        else if (strcmp(r.cmd, "ERRCODE") == 0)
        {
            strncpy(d.errcode, body, sizeof d.errcode - 1);
            d.has_errors = strstr(body, "no errors") ? 0 : 1;
        }
        if (r.src == Src::Gpio)
        {
            if (strcmp(r.cmd, "ACTIVE") == 0)
                strcpy(d.gpio_phase, d.active == 1 ? "power_stage_active" : "power_stage_inactive");
            else if (r.bell)
                strcpy(d.gpio_phase, "drive_error");
            else
                strcpy(d.gpio_phase, "replied");
        }
    }
    else
    {
        d.comm_ok = false;
        d.timeouts++;
        if (r.src == Src::Gpio)
            strcpy(d.gpio_phase, r.status == Status::Timeout ? "ambiguous_timeout" : "comm_error");
    }
    mgmt_emit_result(r, note);
}
