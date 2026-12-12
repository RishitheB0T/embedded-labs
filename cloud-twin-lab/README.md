# cloud-twin-lab: a fleet digital twin in the cloud, with AI fault detection

**The one idea:** cars send a small summary of their signals to a server
every second. The server keeps a live copy of each car (its "twin"), stores
everything, and uses statistics and two small AI models to notice when a
car's data stops making sense, for example a broken speed sensor or a brake
pad that keeps rubbing.

This module takes your **virtual-ecu** project one step further. virtual-ecu had
one car and one dashboard on your laptop. Here you get **four cars**, a
message **broker**, a **time-series database**, a **twin service** that can
**replay** old drives, and an **AI** section, all started with one command.
It is the lighter, cloud-and-AI side of your Role 1 work: keep it to a few
evenings.

Everything runs locally in Docker. No cloud account, no card, no cost.

## Run it (Ubuntu VM, WSL2 or any machine with Docker)

You need Docker with Compose v2, and the `virtual-ecu` folder next to this
one.

```bash
cd cloud-twin-lab
docker compose up -d --build     # first time about 5 minutes; downloads about 1 GB (the database image is the big one)
# open http://localhost:8088      the fleet dashboard
bash scripts/verify.sh           # 22 end-to-end checks, a minute or two
docker compose logs -f twin      # watch alerts appear
docker compose down              # stop (add -v to delete the stored data too)
```

**Try this first:** on the dashboard pick `car-01`, choose `noisy` and press
*Inject fault*. Within about 2 seconds the car's card says ALARM, blames the
speed sensor, and names the likely fault. Set it back to `none`. Then try
`brake_drag`: now the twin blames the drivetrain or brakes, because the
sensors still agree with each other. `car-03` is the test car: it gets one
fault in every drive by itself. Pick one of its drives under *Replay* and
watch the same alarm happen again.

## The picture

```
 one container per car                                        "the cloud"
+---------------------------------+
| fleet_plant  ecu  restbus       |   MQTT    +-----------+   MQTT   +--------+  SQL  +-------------+
|   \__ private CAN bus __/       | --------> | mosquitto | -------> | ingest | ----> | TimescaleDB |
| driver.py (test bench)          |           |  broker   |          +--------+       +-------------+
| gateway.py (CAN -> MQTT) <------| <-- cmd --|           | -------> +-------------------------+  |
+---------------------------------+           +-----------+          | twin: mirror, judge,    | <+ history,
      x4: car-01 commuter, car-02 highway,                           | replay, dashboard :8088 |    replays
          car-03 test car, car-04 loaded van (2,100 kg)              +-------------------------+
```

**Memory hook: "Bus, Box, Broker, Base, Brain."** The CAN *bus* in each car,
the gateway *box* that packs the data, the *broker* that delivers it, the data*base*
that remembers it, and the twin's *brain* that judges it.

## The parts, one layer at a time

### 1. Four cars, each with its own private CAN bus (`car/`)

Each car is one container running virtual-ecu's real cruise ECU and restbus,
plus a plant program built on virtual-ecu's physics. A *container* is a
sealed box with its own programs and its own network, so each car's
"wire" (virtual-ecu's UDP fallback on the box's own loopback) is private, just
like in a real car.

`fleet_plant.c` is virtual-ecu's plant with three additions: each car can have
its own mass (the van is heavier), the sensors have a little everyday noise
(real sensors always do), and the test bench can inject five faults:

| fault | what happens | who notices first |
|---|---|---|
| `stuck` | speed sensor freezes at one value | the twin; the ECU only when the value jumps back |
| `noisy` | speed jitters 10 times more than normal | the twin; the ECU never |
| `spikes` | +60 km/h for 10 ms, once a second | the ECU's own plausibility check, and the twin |
| `drift` | speed slowly reads up to 20 % too high | the twin, but slowly |
| `brake_drag` | a brake pad keeps rubbing (360 N); every sensor is fine | only the twin's physics |

`driver.py` is the **test bench**: it plays the driver and the road (cruise
speed, hills, faults) through CAN frames, and marks each drive with a small
`BENCH_INFO` frame that we added to the DBC (`car/fleet.dbc`).

### 2. The gateway: CAN in, JSON out (`car/gateway.py`)

The bus carries about 230 frames a second. The gateway:

1. **decodes** each frame into named signals with the DBC file (cantools),
2. **samples** 10 times a second: throttle, brake and acceleration are averaged
   over each 100 ms; speed keeps its last, smallest and largest value, so a
   10 ms spike is not lost,
3. **batches** 10 samples into one message per second (about 1.1 KB, under
   AWS IoT Core's 5 KB billing block),
4. **publishes** it with MQTT to `vehicles/<car>/telemetry`,
5. **buffers** while the broker is unreachable and sends it later, oldest first
   (*store and forward*, like a car in a tunnel; `verify.sh` stops the broker
   for 20 s and checks that no sample is missing),
6. **listens** on `vehicles/<car>/cmd` and turns cloud commands into CAN frames.

One message, shortened:

```json
{"car":"car-01","seq":42,"t0":1797041797000,"dt_ms":100,"n":10,
 "signals":{"speed_kph":[80.01,79.98,...],"throttle_pct":[11.5,11.7,...], ...}}
```

**Java analogy:** an Adapter. CAN bytes go in, JSON comes out, like a
Jackson `ObjectMapper` fed by a socket. The columns-not-rows layout writes
each signal name once instead of ten times.

### 3. MQTT and the broker (`broker/mosquitto.conf`)

**MQTT** is a small publish/subscribe protocol made for devices on weak
networks. Cars *publish* to a *topic* (a path like `vehicles/car-03/telemetry`);
programs *subscribe* to topics; the **broker** (Mosquitto here) delivers each
message to every subscriber. Nobody talks to anybody directly.

- `+` matches one level: `vehicles/+/telemetry` = every car's telemetry. `#` matches everything below.
- **QoS 1** = "at least once": the broker resends until it gets an acknowledgement, so
  a message may arrive twice. The database ignores repeats (unique key on car and time).
- **Retained** message: the broker keeps the last one per topic for new subscribers.
  Each car's `status` ("online", model, mass) is retained.
- **Last Will**: a message ("offline") each car leaves with the broker when it
  connects. If the car vanishes without saying goodbye, the broker publishes it
  *for* the car: at once if the connection breaks, or after about 7 seconds
  (1.5 × the 5 s keepalive) if the car just goes silent, like in a tunnel.
  Try `docker compose stop car-04`: the twin shows it offline straight away.

**Java analogy:** JMS or Kafka topics, with the broker as the message bus.

### 4. The time-series store (`db/init.sql`, `cloud/cloudtwin/ingest.py`)

`ingest.py` subscribes to every car and writes each sample as a row in
**TimescaleDB**, which is PostgreSQL with time-series extras. To Java it is
plain Postgres: plain SQL, plain JDBC. The extras:

- a **hypertable** cuts the table into 1-hour chunks behind the scenes, so
  "last 5 minutes of car-03" touches one small chunk;
- `time_bucket('1 minute', time)` groups by minute, hour, and so on;
- a **continuous aggregate** (`telemetry_1m`) keeps per-minute averages up to date by itself;
- a **retention policy** drops raw rows after 30 days.

Try it: `docker compose exec db psql -U twin -d fleet -c "SELECT * FROM telemetry_1m ORDER BY minute DESC LIMIT 8;"`

### 5. The twin service (`cloud/cloudtwin/twin_server.py`)

For each car the service keeps a `CarTwin` object, updated by every sample.

- **Mirror:** the latest signals (*reported* state) next to the last command the
  cloud sent (*desired* state). AWS calls this pair a *device shadow*. Set a
  cruise speed on the dashboard and watch it go "in sync" (about 1 s).
- **Judge:** its own physics copy plus three detectors (next section).
- **Replay:** a replay twin reads a recorded drive from the database and goes
  through the *same* `update()` code as live data. That is how teams try a new
  detector on yesterday's data ("re-simulation").

**Java analogy:** a `Map<String, CarTwin>` updated by message listeners (the
Observer pattern), behind a tiny REST controller. Replay is *event sourcing*:
rebuild an object's state by feeding it its recorded events again.

## The AI part: from statistics to small models

### Step 1: residuals, the twin's best trick

A **residual** is "what is left over that the model cannot explain". For every
sample the twin computes two (`cloudtwin/features.py`):

- `r_imu` = slope of the speed signal minus the accelerometer reading. Two
  sensors that must agree. If they disagree, a **sensor** is wrong.
- `r_phys` = slope of the speed signal minus what the twin's physics predicts
  from throttle, brake and hill. If only this one is off, the car itself
  behaves differently: a **mechanical** problem (`brake_drag`).

On healthy driving both stay tiny: about ±0.04 m/s² (one standard deviation).

### Step 2: statistics (no training)

A **z-score** says how many standard deviations a value is from normal (like
"3 sigma" on a grading curve). The statistics detector smooths each residual's
z-score over 0.3 s and alarms when it stays above 4 for half a second. One
hard rule joins it: no real car changes speed by 3 km/h within 100 ms.

### Step 3: isolation forest

Every second the twin also summarises the last 2 seconds as 11 numbers
(residual averages and spreads, how shaky the speed is, the biggest jump, the
share of samples where speed did not change *at all*, speed, throttle, brake, hill).

An **isolation forest** plays "20 questions" with random yes/no splits such
as "is speed jitter above 0.3?". A strange window gets isolated after only a few
questions; a normal one hides in the crowd and needs many. Few questions =
high anomaly score. It needs **no labels**, so it was trained on all training
windows, faults included.

### Step 4: a small autoencoder

An **autoencoder** is a small neural network that squeezes the 11 numbers
down to 4 and rebuilds them (11 → 8 → 4 → 8 → 11; scikit-learn's
`MLPRegressor`, no GPU). Trained only on healthy windows, it rebuilds normal
driving well and strange windows badly. The rebuild error is the score.
Think of it as zip and unzip: it only learned to compress what healthy cars look like.

### Step 5: naming the fault

Because the faults are *simulated*, every training window has a label, for free.
A random forest classifier learns to name the fault; the car's card on the
dashboard then reads "speed sensor · likely noisy". This is a big reason simulation matters for AI: real
fleets rarely have labels.

### Results (`expected-output/ai_report.txt`)

Data: 6 car-hours collected at 10x speed (80 drives, 35 with an injected fault).
Split by drive and by time: the first 50 % of each car's drives train, the next
15 % set the alarm lines, the last 35 % are the exam. The exam has 19 injected
faults the models never saw, and 1.7 hours of healthy driving.

| fault | ECU's own check | statistics | isolation forest | autoencoder |
|---|---|---|---|---|
| stuck | 6/7 (39 s) | 7/7 (8 s) | 7/7 (2.5 s) | 7/7 (2.5 s) |
| noisy | 0/3 | 3/3 (0.9 s) | 3/3 (1.9 s) | 3/3 (1.4 s) |
| spikes | 2/2 (0.6 s) | 2/2 (0.9 s) | **0/2** | 2/2 (2.3 s) |
| drift | 1/1 (56 s) | 1/1 (31 s) | 1/1 (1.7 s) | 1/1 (2.7 s) |
| brake_drag | 0/6 | 6/6 (0.9 s) | **2/6** | 6/6 (2.2 s) |
| false alarms | 0 in 1.7 h | 0 in 1.7 h | 0 in 1.7 h | 0 in 1.7 h |

Caught = an alarm between the fault's start and 5 s after its end (median
delay in brackets). The fault namer named 97 % of faulty exam windows correctly.

What to read from it:

- **The ECU alone misses most faults.** It catches spikes, and catches `stuck`
  and `drift` only when the reading jumps back at the end. This is the reason a
  cloud twin exists.
- **Statistics on good residuals are strong.** Physics knowledge did most of the work.
- **The isolation forest missed spikes and most brake drags.** It was trained on
  windows *with* faults in them, and each fault gave dozens of similar windows.
  To the forest they formed a crowd, not a stranger ("masking"). The
  autoencoder, trained on healthy windows only, does not have this problem.
- **The exam is small.** "0 false alarms in 1.7 hours" is not "never". Collect
  more with `scripts/collect_and_train.sh` and the numbers firm up.

### False alarms, the real enemy

A **false alarm** is an alarm on a healthy car. Why they decide whether a system is usable:

- **Base rates.** Say a detector wrongly flags 1 window in 1,000 (99.9 % right).
  A fleet of 10,000 cars sends 3,600 windows an hour each: that is 36,000 false
  alarms an hour. Nobody can check that many.
- **Where to draw the alarm line.** Lower lines catch faults sooner and raise
  more false alarms. Here the line is the 99.5th percentile of healthy scores.
- **Persistence.** Require the score to stay high for a while. Autoencoder with the line
  at the 99th percentile: 1.18 false alarms per hour when one window is
  enough, 0.59 with two in a row, 0 with three, and all 19 faults still caught.
- **A twin with wrong parameters.** Tell the twin the van weighs 1,500 kg instead
  of 2,100 kg and the statistics detector raises **57 false alarms per hour** on
  the healthy van (0 with the right mass): uphill, the heavy van looks exactly
  like a car with a dragging brake. Try it live: `TWIN_USE_CAR_MASS=0 docker compose up -d twin`.
- **New situations.** A model only knows the driving it was trained on. A route,
  load or weather it never saw can look "strange" without being broken.

## How this maps to AWS, Azure and Google Cloud

Only the plumbing changes; the ideas, topics and JSON stay the same. Pointing
`gateway.py` at AWS IoT Core would mean a new host, port 8883 and the car's
own X.509 certificate (`client.tls_set(...)` in paho), nothing else.

| this lab | AWS | Azure | Google Cloud |
|---|---|---|---|
| Mosquitto broker | AWS IoT Core (MQTT, per-device certificates) | Azure IoT Hub, or Event Grid's MQTT broker | no managed IoT broker since Cloud IoT Core closed (16 Aug 2023): a partner or self-run MQTT broker (EMQX, HiveMQ) into Pub/Sub |
| `gateway.py` on each car | your own edge agent, or AWS IoT Greengrass v2 | Azure IoT Edge | your own agent |
| `ingest.py` | an IoT Core rule writing to the database | IoT Hub routing into Fabric Eventstream | Pub/Sub into Dataflow |
| TimescaleDB | Amazon Timestream for InfluxDB | Fabric Eventhouse or Azure Data Explorer | BigQuery or Bigtable |
| desired / reported state | IoT Device Shadow | IoT Hub device twins | your own service plus Firestore |
| twin service | your service on ECS or EKS; AWS IoT TwinMaker for 3D twins | your service on Container Apps or AKS; Azure Digital Twins | your service on Cloud Run or GKE |
| `ai_train.py` | SageMaker AI (its built-in Random Cut Forest is a cousin of the isolation forest) | Azure Machine Learning | Vertex AI |
| `docker compose` | ECS or EKS | Container Apps or AKS | Cloud Run or GKE |

Closed or closing, so do not plan on them (checked December 2026): AWS IoT
FleetWise (closed to new customers, 2026), Timestream for LiveAnalytics (closed
to new customers 20 June 2025; AWS points to Timestream for InfluxDB), AWS IoT
Events (ended 20 May 2026), AWS IoT Analytics (ended 15 December 2025), Amazon
Lookout for Equipment (being retired), Azure Time Series Insights (retired 31
March 2025), Azure AI Anomaly Detector (retired 1 October 2026), Google Cloud IoT Core
(closed 16 August 2023). All three clouds have free tiers, but each asks for
a card; this lab needs none.

## What was checked (12 December 2026, in this project's sandbox)

- The car image (virtual-ecu built with its own strict `-Werror` flags, plus
  `fleet_plant.c` under the same flags) and the cloud image build; all eight
  containers start with `docker compose up -d`.
- `bash scripts/verify.sh`: **22 of 22 checks passed** (`expected-output/verify.txt`):
  telemetry from all 4 cars, messages of 10 samples under 5 KB, rows stored with
  under 3 s delay, the per-minute aggregate, the van's mass learnt from its
  birth message, a cloud command reported back in 1 s, `noisy` and `brake_drag`
  alarms within 2 s blamed on the right part (sensor vs brakes) and cleared
  after removal, no missing samples across a 20 s broker outage, a car going
  offline and back, a recorded faulty drive replayed with its alarms, and both
  trained models scoring live data.
- Training: `docker compose run --rm ai` on the shipped dataset, results above.

## Files

| path | what it is |
|---|---|
| `compose.yaml` | the whole system: broker, database, ingest, twin, 4 cars, plus the `ai` and `verify` jobs |
| `car/` | `fleet_plant.c`, `driver.py` (test bench), `gateway.py`, `fleet.dbc`, `Dockerfile` |
| `broker/mosquitto.conf`, `db/init.sql` | broker settings, tables and time-series policies |
| `cloud/cloudtwin/` | `ingest.py`, `twin_server.py`, `physics.py`, `features.py`, `detectors.py`, `ai_export.py`, `ai_train.py`, `verify.py`, `static/index.html` (dashboard) |
| `models/detectors.joblib` | the trained models the twin loads (a Python pickle: only load files you made yourself) |
| `dataset/` | the 6 car-hours used for training (`fleet.csv.gz`) and each car's mass (`cars.json`) |
| `expected-output/` | `verify.txt`, `ai_report.txt`, `ai_metrics.json` from the runs above |
| `scripts/` | `verify.sh` (all checks), `collect_and_train.sh` (your own data, 10 minutes, then training) |
