-- init.sql - creates the tables the first time the database starts.
--
-- TimescaleDB is PostgreSQL plus time-series features. To your Java code it is
-- just Postgres: plain SQL, plain JDBC. What it adds:
--   * hypertables: a table cut into time chunks (here 1 hour each) behind the
--     scenes, so "last 5 minutes of car-03" only touches one small chunk;
--   * time_bucket(): GROUP BY minute, hour, ...;
--   * continuous aggregates: per-minute summaries kept up to date by itself;
--   * retention: old raw data is dropped automatically.

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- One row per sample: 10 rows a second for every car.
CREATE TABLE telemetry (
    time           timestamptz      NOT NULL,
    car_id         text             NOT NULL,
    speed_kph      real,
    speed_min_kph  real,             -- smallest speed seen inside the 100 ms
    speed_max_kph  real,             -- largest  (so a 10 ms spike is not lost)
    accel_mps2     real,             -- accelerometer, a separate sensor
    throttle_pct   real,
    brake_pct      real,
    grade_pct      real,
    set_speed_kph  real,
    cruise_state   smallint,         -- 0 OFF, 1 ACTIVE, 2 FAULT
    fault_flags    smallint,         -- the ECU's own fault bits
    odometer_m     double precision,
    ignition       smallint,
    gear           smallint,
    drive          bigint,           -- which test drive (its start time, Unix seconds)
    route          smallint,
    bench_fault    smallint,         -- the fault the test bench injected: the GROUND TRUTH.
                                     -- Only for scoring detectors, never as a detector input.
    UNIQUE (car_id, time)            -- a repeated (QoS 1) message cannot create a second row
);
SELECT create_hypertable('telemetry', by_range('time', INTERVAL '1 hour'));
CREATE INDEX ON telemetry (car_id, drive);

CREATE TABLE events (
    time    timestamptz NOT NULL,
    car_id  text        NOT NULL,
    kind    text        NOT NULL,   -- status, cruise_state, fault_flags, bench_fault, drive, command
    value   jsonb
);
SELECT create_hypertable('events', by_range('time', INTERVAL '1 day'));

CREATE TABLE alerts (
    time      timestamptz NOT NULL,
    car_id    text        NOT NULL,
    detector  text        NOT NULL, -- stats, iforest, autoencoder
    kind      text,
    score     real,
    detail    jsonb
);
SELECT create_hypertable('alerts', by_range('time', INTERVAL '1 day'));

-- A per-minute summary of every car that TimescaleDB keeps up to date itself.
CREATE MATERIALIZED VIEW telemetry_1m
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT time_bucket('1 minute', time) AS minute,
       car_id,
       avg(speed_kph)    AS avg_speed_kph,
       max(speed_kph)    AS max_speed_kph,
       avg(throttle_pct) AS avg_throttle_pct,
       max(fault_flags)  AS ecu_fault_flags,
       count(*)          AS samples
FROM telemetry
GROUP BY minute, car_id
WITH NO DATA;

SELECT add_continuous_aggregate_policy('telemetry_1m',
       start_offset => INTERVAL '2 hours', end_offset => INTERVAL '1 minute',
       schedule_interval => INTERVAL '1 minute');

-- Keep raw samples for 30 days; the per-minute summary stays.
SELECT add_retention_policy('telemetry', INTERVAL '30 days');
