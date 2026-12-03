#include "rs232.h"
#include "pico/stdlib.h"
#include "hardware/uart.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

static inline uint32_t now_ms() { return to_ms_since_boot(get_absolute_time()); }

void Rs232Manager::init(ResultCb cb, void *user)
{
    cb_ = cb;
    user_ = user;
    uart_init(ASG_UART, ASG_BAUD);
    gpio_set_function(PIN_UART_TX, GPIO_FUNC_UART);
    gpio_set_function(PIN_UART_RX, GPIO_FUNC_UART);
    uart_set_format(ASG_UART, 8, 1, UART_PARITY_NONE);
    uart_set_hw_flow(ASG_UART, false, false);
    uart_set_fifo_enabled(ASG_UART, true);
    while (uart_is_readable(ASG_UART))
        uart_getc(ASG_UART);
    for (auto &j : queue_)
        j.used = false;
}

bool Rs232Manager::enqueue(Src src, uint8_t prio, int16_t addr, const char *cmd, uint32_t timeout_ms, uint32_t *id)
{
    for (auto &j : queue_)
    {
        if (j.used)
            continue;
        j.used = true;
        j.src = src;
        j.prio = prio;
        j.addr = addr;
        j.id = next_id_++;
        j.timeout_ms = timeout_ms ? timeout_ms : DEFAULT_TIMEOUT_MS;
        j.t_enq = now_ms();
        strncpy(j.cmd, cmd, CMD_MAX - 1);
        j.cmd[CMD_MAX - 1] = 0;
        if (id)
            *id = j.id;
        return true;
    }
    stats.queue_full++;
    return false;
}

int Rs232Manager::cancel_pending(Src src, const char *cmd)
{
    int n = 0;
    for (auto &j : queue_)
        if (j.used && j.src == src && (!cmd || strcmp(j.cmd, cmd) == 0))
        {
            j.used = false;
            n++;
        }
    return n;
}

int Rs232Manager::pending() const
{
    int n = 0;
    for (auto &j : queue_)
        n += j.used;
    return n;
}

void Rs232Manager::send_line(const char *cmd)
{
    while (uart_is_readable(ASG_UART))
        uart_getc(ASG_UART);
    rxlen_ = 0;
    overflow_ = false;
    uart_puts(ASG_UART, cmd);
    uart_putc_raw(ASG_UART, '\r');
    t_start_ = now_ms();
    stats.tx_lines++;
}

void Rs232Manager::start_next()
{
    int best = -1;
    for (int i = 0; i < QUEUE_SIZE; i++)
    {
        Job &j = queue_[i];
        if (!j.used)
            continue;
        if (best < 0 || j.prio < queue_[best].prio || (j.prio == queue_[best].prio && j.id < queue_[best].id))
            best = i;
    }
    if (best < 0)
        return;
    cur_ = queue_[best];
    queue_[best].used = false;

    if (cur_.src != Src::Service && now_ms() - cur_.t_enq > STALE_MS)
    {
        stats.dropped_stale++;
        state_ = Idle;
        rxlen_ = 0;
        finish(Status::Stale);
        return;
    }
    if (cur_.addr >= 0 && cur_.addr != cur_addr_)
    {
        char sel[16];
        snprintf(sel, sizeof sel, "\\ %d", cur_.addr);
        state_ = WaitSelect;
        send_line(sel);
    }
    else
    {
        state_ = WaitCmd;
        send_line(cur_.cmd);
    }
}

static bool ends_with_prompt(const char *b, uint16_t n)
{
    return n >= 3 && memcmp(b + n - 3, PROMPT, 3) == 0;
}

void Rs232Manager::finish(Status st)
{
    static Result r;
    r.id = cur_.id;
    r.src = cur_.src;
    r.addr = cur_.addr;
    r.status = st;
    strncpy(r.cmd, cur_.cmd, CMD_MAX);
    memcpy(r.raw, rx_, rxlen_);
    r.raw[rxlen_] = 0;
    r.rawlen = rxlen_;
    r.bell = memchr(rx_, 0x07, rxlen_) != nullptr;

    // Body = reply without echoed command and without trailing prompt.
    uint16_t off = 0, end = rxlen_;
    if (ends_with_prompt(r.raw, end))
        end -= 3;
    const char *nl = (const char *)memchr(r.raw, '\n', end);
    size_t clen = strlen(cur_.cmd);
    if (nl && (size_t)(nl - r.raw) >= clen && memcmp(r.raw, cur_.cmd, clen) == 0)
        off = (uint16_t)(nl - r.raw + 1);
    else if (!nl && end >= clen && memcmp(r.raw, cur_.cmd, clen) == 0)
        off = (uint16_t)end;
    while (end > off && (r.raw[end - 1] == '\r' || r.raw[end - 1] == '\n' || r.raw[end - 1] == ' '))
        end--;
    r.body_off = off;
    r.body_len = end - off;

    if (st == Status::Ok && cur_.src == Src::Service)
        track_service_address(r);
    state_ = Idle;
    if (cb_)
        cb_(r, user_);
}

// Raw service commands "\ N" change the selected drive; keep the tracker in sync.
void Rs232Manager::track_service_address(const Result &r)
{
    if (r.cmd[0] != '\\')
        return;
    const char *p = r.cmd + 1;
    while (*p == ' ')
        p++;
    cur_addr_ = (*p >= '0' && *p <= '9' && !r.bell) ? (int16_t)atoi(p) : -1;
}

void Rs232Manager::poll()
{
    if (state_ == Idle)
    {
        start_next();
        return;
    }

    while (uart_is_readable(ASG_UART))
    {
        char c = (char)uart_getc(ASG_UART);
        if (rxlen_ < RX_BUF_SIZE)
            rx_[rxlen_++] = c;
        else
            overflow_ = true;
    }

    if (overflow_)
    {
        stats.overflows++;
        cur_addr_ = -1;
        finish(Status::Overflow);
        return;
    }

    if (ends_with_prompt(rx_, rxlen_))
    {
        stats.rx_complete++;
        if (state_ == WaitSelect)
        {
            bool failed = memchr(rx_, 0x07, rxlen_) != nullptr || strstr(rx_, "ERR") != nullptr;
            if (failed)
            {
                cur_addr_ = -1;
                finish(Status::SelectFailed);
                return;
            }
            cur_addr_ = cur_.addr;
            state_ = WaitCmd;
            send_line(cur_.cmd);
            return;
        }
        finish(Status::Ok);
        return;
    }

    uint32_t limit = cur_.timeout_ms;
    if (now_ms() - t_start_ > limit)
    {
        stats.timeouts++;
        cur_addr_ = -1;  // unknown after an ambiguous timeout; never retried automatically
        rx_[rxlen_] = 0;
        finish(Status::Timeout);
    }
}
