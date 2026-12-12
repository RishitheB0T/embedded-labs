/*
 * fleet_plant.c - One car of the fleet.
 *
 * This is virtual-ecu's plant program (plant/plant_main.c) with three additions,
 * so that four cars are not four identical clones:
 *
 *   1. Per-car parameters from environment variables. CAR_MASS_KG lets one
 *      car be a loaded van (heavier than the sedans).
 *   2. Everyday sensor noise. Real sensors are never perfectly smooth, and
 *      that small, harmless wobble is exactly what makes anomaly detection
 *      hard and causes false alarms. CAR_SPEED_NOISE_KPH, CAR_ACCEL_NOISE_MPS2.
 *   3. Two more faults the test bench can inject:
 *        DRIFT      - the speed sensor slowly reads too high (gain error),
 *        BRAKE_DRAG - a brake pad keeps rubbing. A mechanical fault: every
 *                     sensor is fine, the car just needs more throttle.
 *
 * The physics (plant/vehicle_model.c), the CAN bus code (common/) and the
 * message layouts (common/can_messages.h) are virtual-ecu's, compiled unchanged.
 *
 * The accelerometer: virtual-ecu's VEHICLE_SPEED frame also carries the car's
 * acceleration. Here we treat it as a second, independent sensor (an IMU):
 * a broken SPEED sensor does not break the accelerometer. That redundancy is
 * what the cloud twin uses to tell "sensor fault" from "mechanical fault".
 *
 * Run:  ./fleet_plant [ifname] [--log file.csv]
 */
#define _GNU_SOURCE
#include <math.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "can_bus.h"
#include "can_messages.h"
#include "sim_clock.h"
#include "vehicle_model.h"

#define STEP_MS              10
#define ACTUATOR_TIMEOUT_MS  100   /* no valid command for 100 ms -> release throttle */

/* The two extra faults. 0..3 are virtual-ecu's (none, stuck, noisy, spikes). */
#define FAULT_DRIFT        4
#define FAULT_BRAKE_DRAG   5
#define DRIFT_RATE_PER_S   0.005   /* the sensor's gain error grows 0.5 % per second... */
#define DRIFT_MAX          0.20    /* ...up to +20 %                                    */
#define BRAKE_DRAG_PCT     3.0     /* a rubbing pad = 3 % brake, about 360 N            */

static volatile sig_atomic_t g_running = 1;
static void on_signal(int sig) { (void)sig; g_running = 0; }

/* Gaussian random number (Box-Muller), mean 0, spread 1. */
static double randn(void) {
    double u1 = (rand() + 1.0) / ((double)RAND_MAX + 2.0);
    double u2 = (rand() + 1.0) / ((double)RAND_MAX + 2.0);
    return sqrt(-2.0 * log(u1)) * cos(2.0 * M_PI * u2);
}

static double env_double(const char *name, double fallback) {
    const char *s = getenv(name);
    return (s && *s) ? atof(s) : fallback;
}

/* Turn the TRUE speed into what a (possibly broken) sensor reports.
 * fault_s = how long the current fault has been active, in seconds.      */
static double speed_sensor(uint8_t fault, double true_kph, double *stuck_kph, unsigned tick,
                           double fault_s, double noise_kph) {
    double healthy = true_kph + noise_kph * randn();      /* everyday wobble */
    switch (fault) {
    case FAULT_STUCK:  return *stuck_kph;                            /* frozen value          */
    case FAULT_NOISY:  return healthy + 0.5 * randn();               /* jittery, 10x normal   */
    case FAULT_SPIKES: return (tick % 100 == 0) ? healthy + 60.0 : healthy; /* 1 spike a second */
    case FAULT_DRIFT:  return healthy * (1.0 + fmin(DRIFT_MAX, DRIFT_RATE_PER_S * fault_s));
    default:           *stuck_kph = healthy; return healthy;  /* also BRAKE_DRAG: sensor is fine */
    }
}

int main(int argc, char **argv) {
    const char *ifname = "vcan0";
    const char *log_path = NULL;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--log") == 0 && i + 1 < argc) log_path = argv[++i];
        else ifname = argv[i];
    }
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    can_bus_t bus;
    if (can_bus_open(&bus, ifname) != 0) return 1;
    /* can_bus_open seeds rand(); give each car its own random stream too. */
    srand((unsigned)env_double("CAR_SEED", (double)getpid()) ^ (unsigned)time(NULL));

    vehicle_params_t params = vehicle_default_params();
    params.mass_kg = env_double("CAR_MASS_KG", params.mass_kg);
    const double speed_noise = env_double("CAR_SPEED_NOISE_KPH", 0.05);
    const double accel_noise = env_double("CAR_ACCEL_NOISE_MPS2", 0.05);

    printf("[plant] car on %s (%s), mass %.0f kg, sensor noise %.2f km/h, speed-up x%.1f\n",
           ifname, can_bus_backend_name(&bus), params.mass_kg, speed_noise, sim_speedup());

    FILE *log = log_path ? fopen(log_path, "w") : NULL;
    if (log) fprintf(log, "time_s,throttle_pct,brake_pct,grade_pct,true_speed_kph,reported_speed_kph,accel_mps2,fault\n");

    vehicle_model_t car;
    vehicle_init(&car, &params);

    vehicle_inputs_t in = {0};
    uint8_t sensor_fault = FAULT_NONE;
    unsigned fault_start_tick = 0;
    double stuck_kph = 0.0;
    int ms_since_cmd = ACTUATOR_TIMEOUT_MS;
    uint8_t tx_counter = 0;
    unsigned tick = 0, rx_bad = 0;

    sim_clock_t clk;
    sim_clock_init(&clk, STEP_MS);

    while (g_running) {
        /* ---- 1. Receive everything waiting on the bus ---- */
        can_frame_t f;
        while (can_bus_recv(&bus, &f, 0) == 1) {
            msg_actuator_cmd_t act;
            msg_env_cmd_t env;
            if (f.id == MSG_ACTUATOR_CMD) {
                if (decode_actuator_cmd(&f, &act)) {
                    in.throttle_pct = act.throttle_pct;
                    in.brake_pct = act.brake_pct;
                    ms_since_cmd = 0;
                } else {
                    rx_bad++;
                }
            } else if (decode_env_cmd(&f, &env)) {
                in.grade_pct = env.grade_pct;
                if (env.sensor_fault != sensor_fault) fault_start_tick = tick;
                sensor_fault = env.sensor_fault;
                printf("[plant] road grade = %.1f %%, fault = %u\n", env.grade_pct, sensor_fault);
            }
        }

        if (ms_since_cmd >= ACTUATOR_TIMEOUT_MS) { in.throttle_pct = 0.0; in.brake_pct = 0.0; }
        else ms_since_cmd += STEP_MS;

        /* ---- 2. Physics step. A dragging brake adds braking nobody asked for. ---- */
        vehicle_inputs_t actual = in;
        if (sensor_fault == FAULT_BRAKE_DRAG) actual.brake_pct = fmin(100.0, in.brake_pct + BRAKE_DRAG_PCT);
        vehicle_step(&car, &actual, STEP_MS / 1000.0);

        /* ---- 3. Publish what the sensors report ---- */
        double true_kph = vehicle_speed_kph(&car);
        double fault_s = (tick - fault_start_tick) * STEP_MS / 1000.0;
        double reported = fmax(0.0, speed_sensor(sensor_fault, true_kph, &stuck_kph, tick, fault_s, speed_noise));
        double accel_imu = car.s.accel_mps2 + accel_noise * randn();

        msg_vehicle_speed_t sp = {
            .speed_kph = reported, .accel_mps2 = accel_imu,
            .grade_pct = in.grade_pct, .counter = tx_counter,
        };
        tx_counter = (uint8_t)((tx_counter + 1) & 0x0F);
        encode_vehicle_speed(&sp, &f);
        can_bus_send(&bus, &f);

        if (tick % 10 == 0) {
            msg_vehicle_odo_t odo = { .distance_m = car.s.distance_m };
            encode_vehicle_odo(&odo, &f);
            can_bus_send(&bus, &f);
        }

        double t = tick * STEP_MS / 1000.0;
        if (log && tick % 10 == 0)
            fprintf(log, "%.2f,%.1f,%.1f,%.1f,%.2f,%.2f,%.3f,%u\n", t, in.throttle_pct, in.brake_pct,
                    in.grade_pct, true_kph, reported, car.s.accel_mps2, sensor_fault);
        if (tick % 6000 == 0)
            printf("[plant] t=%7.1fs speed=%6.2f km/h thr=%5.1f%% brk=%5.1f%% grade=%4.1f%%\n",
                   t, true_kph, in.throttle_pct, in.brake_pct, in.grade_pct);
        fflush(stdout);

        tick++;
        sim_clock_wait(&clk);
    }

    printf("[plant] stopped. bad frames=%u, timing overruns=%u\n", rx_bad, clk.overruns);
    if (log) fclose(log);
    can_bus_close(&bus);
    return 0;
}
