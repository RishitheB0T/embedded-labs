/*
 * speed_pi_fmu.c - the generated PI controller from Lab 6, packaged as an FMI 2.0 Co-Simulation FMU.
 *
 * Plain idea: an FMU is a zip with a standard plug. Inside: modelDescription.xml
 * (the label: which inputs, outputs and parameters exist) and a compiled library
 * that exports a fixed list of C functions (fmi2Instantiate, fmi2SetReal,
 * fmi2DoStep, fmi2GetReal...). Any tool that speaks FMI can load it: Simulink,
 * CANoe, dSPACE VEOS, Silver, FMPy, and the co-simulation platforms vECUs run on.
 *
 * Java bridge: FMI is an interface; this file is the class that implements it
 * around the generated controller; the .fmu file is the packaged .jar.
 *
 * Inside doStep the controller runs as a 10 ms task, as many times as fit into
 * the communication step, with the inputs held (like an ECU that keeps reading
 * the last CAN value it received).
 *
 * Value references (must match modelDescription.xml):
 */
#include <stdlib.h>
#include <string.h>

#include "fmi2Functions.h"
#include "speed_pi.h"

enum {
    VR_SET_SPEED = 0, VR_SPEED = 1,                       /* inputs                 */
    VR_EFFORT = 2, VR_THROTTLE = 3, VR_BRAKE = 4,         /* outputs                */
    VR_KP = 5, VR_KI = 6, VR_INITIAL_EFFORT = 7           /* parameters             */
};

#define TASK_PERIOD_S 0.010
#define BRAKE_GAIN 0.4f        /* effort -100..0 % becomes brake 0..40 %, as in virtual-ecu */

typedef struct {
    SpeedPi_P  p;              /* calibration values, start from the generated defaults */
    SpeedPi_DW dw;
    SpeedPi_U  u;
    SpeedPi_Y  y;
    double     ki, initial_effort, time, task_accum;
} instance_t;

fmi2Component fmi2Instantiate(fmi2String name, fmi2Type type, fmi2String guid, fmi2String location,
                              const fmi2CallbackFunctions *cb, fmi2Boolean visible, fmi2Boolean logging)
{
    (void)name; (void)guid; (void)location; (void)cb; (void)visible; (void)logging;
    if (type != fmi2CoSimulation) return NULL;
    instance_t *c = calloc(1, sizeof *c);
    if (!c) return NULL;
    c->p = SpeedPi_P_default;
    c->ki = (double)SpeedPi_P_default.ki_ts_half * 2.0 / TASK_PERIOD_S;
    SpeedPi_init(&c->dw, 0.0f);
    return c;
}

fmi2Status fmi2SetupExperiment(fmi2Component c, fmi2Boolean tolDef, fmi2Real tol, fmi2Real start,
                               fmi2Boolean stopDef, fmi2Real stop)
{
    (void)tolDef; (void)tol; (void)stopDef; (void)stop;
    ((instance_t *)c)->time = start;
    return fmi2OK;
}

fmi2Status fmi2ExitInitializationMode(fmi2Component c)
{
    instance_t *i = c;
    SpeedPi_init(&i->dw, (real32_T)i->initial_effort);   /* parameters are final now */
    i->y.effort_pct = (real32_T)i->initial_effort;
    return fmi2OK;
}

fmi2Status fmi2Reset(fmi2Component c)
{
    instance_t *i = c;
    memset(i, 0, sizeof *i);
    i->p = SpeedPi_P_default;
    i->ki = (double)SpeedPi_P_default.ki_ts_half * 2.0 / TASK_PERIOD_S;
    SpeedPi_init(&i->dw, 0.0f);
    return fmi2OK;
}

fmi2Status fmi2GetReal(fmi2Component c, const fmi2ValueReference vr[], size_t n, fmi2Real v[])
{
    instance_t *i = c;
    for (size_t k = 0; k < n; k++) {
        float e = i->y.effort_pct;
        switch (vr[k]) {
        case VR_SET_SPEED: v[k] = i->u.set_kph; break;
        case VR_SPEED: v[k] = i->u.speed_kph; break;
        case VR_EFFORT: v[k] = e; break;
        case VR_THROTTLE: v[k] = e > 0.0f ? e : 0.0f; break;
        case VR_BRAKE: v[k] = e < 0.0f ? -e * BRAKE_GAIN : 0.0f; break;
        case VR_KP: v[k] = i->p.kp; break;
        case VR_KI: v[k] = i->ki; break;
        case VR_INITIAL_EFFORT: v[k] = i->initial_effort; break;
        default: return fmi2Error;
        }
    }
    return fmi2OK;
}

fmi2Status fmi2SetReal(fmi2Component c, const fmi2ValueReference vr[], size_t n, const fmi2Real v[])
{
    instance_t *i = c;
    for (size_t k = 0; k < n; k++) {
        switch (vr[k]) {
        case VR_SET_SPEED: i->u.set_kph = (real32_T)v[k]; break;
        case VR_SPEED: i->u.speed_kph = (real32_T)v[k]; break;
        case VR_KP: i->p.kp = (real32_T)v[k]; break;                     /* calibration */
        case VR_KI: i->ki = v[k]; i->p.ki_ts_half = (real32_T)(v[k] * TASK_PERIOD_S / 2.0); break;
        case VR_INITIAL_EFFORT: i->initial_effort = v[k]; break;
        default: return fmi2Error;
        }
    }
    return fmi2OK;
}

#include "fmi2_stubs.h"   /* from virtual-ecu: Integer/Boolean/String and optional functions */

fmi2Status fmi2DoStep(fmi2Component c, fmi2Real t, fmi2Real h, fmi2Boolean noSetPrior)
{
    (void)noSetPrior;
    instance_t *i = c;
    i->task_accum += h;
    while (i->task_accum >= TASK_PERIOD_S - 1e-9) {      /* the 10 ms task */
        SpeedPi_step(&i->p, &i->dw, &i->u, &i->y);
        i->task_accum -= TASK_PERIOD_S;
    }
    i->time = t + h;
    return fmi2OK;
}
