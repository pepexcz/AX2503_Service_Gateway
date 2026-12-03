#include "pico/stdlib.h"
#include "hardware/watchdog.h"
#include "tusb.h"
#include "gateway.h"

void cdc_service_poll();
void cdc_mgmt_poll();

int main()
{
    // The watchdog may restart the Pico but never touches the drives.
    // After any restart no EN/DIS/RESET is sent until a new GPIO edge arrives.
    gw.init();
    tud_init(BOARD_TUD_RHPORT);
    watchdog_enable(4000, true);
    while (true)
    {
        tud_task();
        cdc_service_poll();
        cdc_mgmt_poll();
        gw.poll();
        watchdog_update();
    }
}
