# Implementation plan

| Stage | State |
|---|---|
| 1 Analysis of working RS232 (UART1 GP4/GP5, 9600 8N1, CR, echo + `-->`) | done (hardware verified) |
| 2 Firmware + GPIO FSM | implemented, builds; not run on hardware |
| 3 Command Manager | implemented, builds; not run on hardware |
| 4 Drive registry (RAM) | implemented; flash persistence TODO |
| 5 Dual CDC | implemented, builds; enumeration not tested |
| 6 Transparent ASCII gateway | implemented, builds |
| 7 Telemetry | implemented (fixed round robin); adaptive scheduling TODO |
| 8 Simulator | done (Python model) |
| 9 Python API | done |
| 10 HAL bridge | done, tested with mock HAL |
| 11 PyVCP panel | draft, untested |
| 12 Service Studio | Overview, Terminal, Service Controls; Parameter Editor/Scope/Config TODO |
| 13 Installer | `install.sh` drafted, untested |
| 14 Tests | python/tests (simulation) |
| 15-16 Docs, dist package | `tools/make_dist.py` |
