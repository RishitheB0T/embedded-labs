# car/Dockerfile - one car of the fleet in one container.
#
# The container holds a whole little car: virtual-ecu's cruise ECU and restbus,
# a plant built on virtual-ecu's physics (fleet_plant.c), the test bench
# (driver.py) and the cloud gateway (gateway.py). They talk over a CAN bus that
# lives INSIDE the container (virtual-ecu's UDP fallback on the container's own
# loopback), so every car has its own private bus, like a real car.
#
# compose.yaml builds it from two folders: this one (".") and virtual-ecu,
# which it passes in under the name "vecu" (additional_contexts).

# ---- Stage 1: compile the C programs (the big image with the compiler) ----
FROM ubuntu:24.04 AS build
RUN apt-get update && apt-get install -y --no-install-recommends cmake gcc make libc6-dev \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY --from=vecu . vecu/
COPY fleet_plant.c .
# virtual-ecu's own build for the ECU, the restbus, the bus monitor and the two libraries...
RUN cmake -S vecu -B build -DCMAKE_BUILD_TYPE=Release \
 && cmake --build build -j --target ecu restbus canmon canbus vehicle \
 # ...then our plant, with the same strict warnings virtual-ecu uses.
 && gcc -O2 -std=c11 -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Wno-sign-conversion -Werror \
        -Ivecu/common -Ivecu/plant fleet_plant.c build/libvehicle.a build/libcanbus.a -lm -o build/fleet_plant

# ---- Stage 2: the small image that runs the car ----
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv \
 && rm -rf /var/lib/apt/lists/* \
 && python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir paho-mqtt==2.2.0 cantools==45.3.1
WORKDIR /app
COPY --from=build /src/build/fleet_plant /src/build/ecu /src/build/restbus /src/build/canmon build/
COPY --from=vecu pytools pytools
COPY fleet.dbc driver.py gateway.py start_car.sh ./
ENV PATH=/opt/venv/bin:$PATH VCAN_BACKEND=udp PYTHONDONTWRITEBYTECODE=1
CMD ["bash", "start_car.sh"]
