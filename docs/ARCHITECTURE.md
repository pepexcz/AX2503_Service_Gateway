# Architecture

```
LinuxCNC --Step/Dir--> Mesa 7i96S ---> AX2503 (OPMODE 4)        (motion, independent of ASG)
Mesa GPIO out (isolated) -> Pico GP2 (EN/DIS), GP3 (RESET)
Pico UART1 GP4/GP5 -> MAX3232 -> AX2503 X8 (9600 8N1, CR, prompt "-->")
Pico USB: CDC0 ASCII SERVICE (transparent), CDC1 telemetry/management (NDJSON v1)
Host: asg_hal.py (HAL pins, read-only) / Service Studio (PyQt6) / Python API
```

## Firmware modules (`firmware/src`)
| File | Role |
|---|---|
| `rs232.*` | Command Manager: single UART transaction, priority queue (DIS 1, RESET 2, EN 3, service 4, poll 5), ends reply at `-->`, strips echo, timeout, overflow guard, stale drop, no automatic retry |
| `gateway.*` | Drive registry, GPIO debounce + edge FSM, telemetry round robin, result classification |
| `cdc_service.cpp` | CDC0 transparent line gateway (no whitelist) |
| `cdc_mgmt.cpp` | CDC1 NDJSON protocol |
| `usb_descriptors.c` | composite device, 2 CDC with IAD |

## Rules implemented
- Boot: GPIO level is the baseline; no EN/DIS/RESET without a new edge. Watchdog restarts Pico only.
- Rising GP2: `\ N`, `EN`, then `ACTIVE` read-back for each enabled drive in configured order; falling: `DIS`.
- Rising GP3: `CLRFAULT` only while enable not requested; never followed by EN.
- A newer request cancels queued opposite GPIO requests; no auto-retry after ambiguous timeout.
- No RS232 watchdog is configured on the drive; loss of Pico/USB does not send DIS.
- Registry changes (`drive_set`) never send commands. Default: Drive 5 only; 6 and 7 prepared, disabled.
- Exclusive service mode pauses telemetry only; GPIO requests are still executed.

## Distinguished states per drive (`phase`)
`queued`, `replied`, `drive_error`, `power_stage_active`, `power_stage_inactive`, `ambiguous_timeout`, `comm_error`, `reset_queued`.

## CDC1 protocol (NDJSON, `v`:1)
Requests: `hello`, `status`, `drives`, `drive_set`, `poll_set`, `service_exclusive`. Responses carry `id`, `ts`, `ok`. Events: `cmd_result`, `gpio_enable_request`, `gpio_disable_request`, `gpio_reset_request`, `gpio_reset_ignored`.
