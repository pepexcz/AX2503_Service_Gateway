#pragma once
#include <stdint.h>
#include <stdbool.h>
#include "config.h"

enum class Src : uint8_t { Gpio, Service, Poll };
enum class Status : uint8_t { Ok, Timeout, SelectFailed, Stale, Overflow };

struct Job {
    bool used;
    Src src;
    uint8_t prio;       // 1 = highest
    int16_t addr;       // -1 = no automatic address selection
    uint32_t id;
    uint32_t timeout_ms;
    uint32_t t_enq;
    char cmd[CMD_MAX];
};

struct Result {
    uint32_t id;
    Src src;
    int16_t addr;
    Status status;
    bool bell;          // reply contains BEL (0x07): drive reported an error
    char cmd[CMD_MAX];
    char raw[RX_BUF_SIZE + 1];  // original bytes as received
    uint16_t rawlen;
    uint16_t body_off;  // reply without echo and prompt
    uint16_t body_len;
};

struct RsStats {
    uint32_t tx_lines, rx_complete, timeouts, overflows, dropped_stale, queue_full;
};

typedef void (*ResultCb)(const Result &, void *);

class Rs232Manager {
public:
    void init(ResultCb cb, void *user);
    bool enqueue(Src src, uint8_t prio, int16_t addr, const char *cmd, uint32_t timeout_ms, uint32_t *id = nullptr);
    // Removes queued (not yet started) jobs; returns count removed.
    int cancel_pending(Src src, const char *cmd_or_null);
    void poll();
    bool idle() const { return state_ == Idle; }
    int pending() const;
    int16_t current_addr() const { return cur_addr_; }
    RsStats stats{};

private:
    enum State { Idle, WaitSelect, WaitCmd };
    void start_next();
    void send_line(const char *cmd);
    void finish(Status st);
    void track_service_address(const Result &r);
    Job queue_[QUEUE_SIZE];
    Job cur_{};
    State state_ = Idle;
    int16_t cur_addr_ = -1;
    char rx_[RX_BUF_SIZE + 1];
    uint16_t rxlen_ = 0;
    bool overflow_ = false;
    uint32_t t_start_ = 0;
    uint32_t next_id_ = 1;
    ResultCb cb_ = nullptr;
    void *user_ = nullptr;
};
