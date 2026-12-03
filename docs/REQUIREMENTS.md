# Requirements (summary of the ASG specification)

Mandatory: independence of motion from Pico/USB/RS232 failure; no ASG pin in enable chain, amp-fault-in or E-STOP;
no RS232 watchdog on the drive; no unsolicited EN/DIS/RESET after restart or config change; no whitelist on the
service channel; C/C++ firmware with Pico SDK, TinyUSB, UART1 GP4/GP5; GP0/GP1 unused (GP0 faulty on tested board);
modular drives 5/6/7 by configuration only; dual CDC; NDJSON telemetry; HAL bridge, PyVCP, Service Studio;
simulator, tests, distribution package.

Out of scope: HW Enable, E-STOP, safety circuits. RS232 is not a safety function.
