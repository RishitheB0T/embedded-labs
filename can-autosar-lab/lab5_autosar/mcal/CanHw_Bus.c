/*
 * CanHw_Bus.c - the real "hardware": the same virtual bus code as virtual-ecu
 * (common/can_bus.c), so this ECU can join the virtual-ecu car on vcan0, or on
 * the UDP fallback with VCAN_BACKEND=udp.
 */
#include <string.h>

#include "CanHw.h"
#include "can_bus.h"

static can_bus_t   s_bus;
static const char *s_ifname = "vcan0";

void CanHw_SetInterface(const char *ifname) { s_ifname = ifname; }
const char *CanHw_BackendName(void) { return can_bus_backend_name(&s_bus); }

int CanHw_Init(void)
{
    return can_bus_open(&s_bus, s_ifname);
}

int CanHw_Send(uint32 id, uint8 len, const uint8 *data)
{
    can_frame_t f = { .id = id, .dlc = len };
    memset(f.data, 0, sizeof f.data);
    memcpy(f.data, data, len);
    return can_bus_send(&s_bus, &f);
}

int CanHw_Receive(uint32 *id, uint8 *len, uint8 *data)
{
    can_frame_t f;
    if (can_bus_recv(&s_bus, &f, 0) != 1) { return 0; }   /* 0 ms: just look, don't wait */
    *id = f.id;
    *len = f.dlc;
    memcpy(data, f.data, 8);
    return 1;
}
