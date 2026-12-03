#pragma once
#include "rs232.h"

struct Drive {
    uint8_t addr;
    char role[8];       // MASTER / SLAVE
    char name[16];
    bool enabled;       // part of autonomous group commands and telemetry
    uint16_t timeout_ms;
    uint8_t order;      // group command order (lower first)
    // runtime
    bool comm_ok;
    uint32_t last_ok_ms;
    int8_t active, ready, remote;  // -1 = unknown
    char drvstat[24];
    char errcode[160];
    int8_t has_errors;  // -1 unknown
    uint32_t timeouts;
    char gpio_phase[20];  // last autonomous operation phase
};

struct PinFilter {
    bool stable, raw;
    uint32_t since;
};

class Gateway {
public:
    void init();
    void poll();
    void on_result(const Result &r);
    // Called by CDC0 for each complete line; returns false if the queue is full.
    bool service_line(const char *line);
    int find_drive(int addr);
    bool exclusive = false;
    uint32_t poll_ms = 1000;
    uint32_t debounce_ms = 20;
    Drive drives[MAX_DRIVES];
    int ndrives = 0;
    bool gpio_enable_req() const { return en_.stable; }
    bool gpio_reset_req() const { return rst_.stable; }
    Rs232Manager rs;

private:
    void sample(unsigned pin, PinFilter &f, bool &edge, bool &level);
    void on_enable_edge(bool level);
    void on_reset_edge();
    void sorted(int *idx, int &n);
    void schedule_poll();
    PinFilter en_{}, rst_{};
    uint32_t last_poll_ms_ = 0;
    int poll_drive_ = 0, poll_cmd_ = 0;
};

extern Gateway gw;
uint32_t now_ms_u();

// Output hooks implemented by the CDC modules.
void service_write(const char *s, uint16_t n);
void mgmt_emit_result(const Result &r, const char *note);
void mgmt_emit_event(const char *event, int addr, const char *detail);
