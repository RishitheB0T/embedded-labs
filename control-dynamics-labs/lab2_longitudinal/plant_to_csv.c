/*
 * plant_to_csv.c - run virtual-ecu's C plant model with a fixed throttle and print CSV.
 *
 * Lab 2 runs this and the Python model side by side: same inputs, same
 * equations, so the two speed traces must agree. That is a back-to-back test
 * between a model and its C implementation, the daily bread of MIL/SIL work.
 *
 * Build (Lab 2 does this for you):
 *   gcc -O2 -I../virtual-ecu/plant plant_to_csv.c ../virtual-ecu/plant/vehicle_model.c -lm -o plant_to_csv
 * Use:
 *   ./plant_to_csv <throttle %> <seconds> <dt in s> <grade %>
 */
#include <stdio.h>
#include <stdlib.h>

#include "vehicle_model.h"

int main(int argc, char **argv)
{
    double throttle = argc > 1 ? atof(argv[1]) : 100.0;
    double seconds  = argc > 2 ? atof(argv[2]) : 20.0;
    double dt       = argc > 3 ? atof(argv[3]) : 0.01;
    double grade    = argc > 4 ? atof(argv[4]) : 0.0;

    vehicle_params_t p = vehicle_default_params();
    vehicle_model_t car;
    vehicle_init(&car, &p);
    vehicle_inputs_t in = { .throttle_pct = throttle, .brake_pct = 0.0, .grade_pct = grade };

    long steps = (long)(seconds / dt + 0.5);
    printf("time_s,speed_kph,accel_mps2,distance_m\n");
    for (long k = 1; k <= steps; k++) {
        vehicle_step(&car, &in, dt);
        /* %.17g prints every digit a double holds, so the comparison is exact */
        printf("%.4f,%.17g,%.17g,%.17g\n", (double)k * dt, vehicle_speed_kph(&car),
               car.s.accel_mps2, car.s.distance_m);
    }
    return 0;
}
