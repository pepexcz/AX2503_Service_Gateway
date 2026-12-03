# Test plan

## Automated (Windows, simulation) - `python -m pytest -q python/tests`
Reply parsing, transparent service channel, boot/restart sends nothing, EN edge + ACTIVE read-back, no repeat on stable level,
DIS edge, refused EN is not "enabled", single-shot RESET, reset ignored during enable, registry change sends nothing,
configurable group order, dead line = ambiguous timeout, NDJSON errors, HAL bridge pins/invalid on loss (mock HAL),
Studio confirmation of risky commands (offscreen Qt).

## Hardware tests still required
1. Flash `asg.uf2`; verify two COM ports enumerate; bootloader not triggered by opening ports.
2. CDC0: `ADDR`, `VER`, `\ 5`, `ACTIVE` against the real drive.
3. GP2/GP3 wiring (Mesa 7i96S isolated outputs, 10 k pull-downs), edge behavior with motor mechanically safe.
4. Verify `CLRFAULT` syntax for firmware 6.68; verify `\ 6`, `\ 7` addressing on the real topology.
5. Power-cycle/unplug Pico while enabled: drive must stay enabled; LinuxCNC unaffected.
6. LinuxCNC target: HAL component, PyVCP, udev rules, install.sh.
