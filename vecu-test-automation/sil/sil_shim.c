/*
 * sil_shim.c - a thin adapter so Python can call the REAL ECU code.
 *
 * Plain idea: we compile virtual-ecu's own cruise_control.c, pid.c and
 * vehicle_model.c (unchanged) into one shared library (.so). Python loads it
 * with ctypes and calls cruise_step() directly. This file adds only two
 * helpers the Python side needs.
 *
 * Java bridge: the .so is like a native library loaded with System.loadLibrary,
 * and ctypes is JNA. Like JNA, ctypes trusts you blindly: if the Python copy
 * of a struct has a field in the wrong place, it silently reads garbage. So we
 * export the real sizes and offsets and the Python side checks them at load.
 */
#include <stddef.h>

#include "cruise_control.h"
#include "vehicle_model.h"

size_t sil_layout(int what);
void sil_vehicle_init(vehicle_model_t *vm);

size_t sil_layout(int what) {
    switch (what) {
    case 0: return sizeof(cruise_inputs_t);
    case 1: return sizeof(cruise_outputs_t);
    case 2: return sizeof(cruise_ctrl_t);
    case 3: return sizeof(vehicle_model_t);
    case 4: return offsetof(cruise_inputs_t, driver_set_speed_kph);
    case 5: return offsetof(cruise_inputs_t, gear);
    case 6: return offsetof(cruise_outputs_t, state);
    case 7: return offsetof(cruise_outputs_t, fault_flags);
    case 8: return sizeof(pid_ctrl_t);
    default: return 0;
    }
}

/* vehicle_default_params() returns a struct by value; easier to wrap here. */
void sil_vehicle_init(vehicle_model_t *vm) {
    vehicle_params_t p = vehicle_default_params();
    vehicle_init(vm, &p);
}
