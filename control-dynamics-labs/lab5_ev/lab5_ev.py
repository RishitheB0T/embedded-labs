#!/usr/bin/env python3
"""
Lab 5 - An electric car's powertrain: battery, motor, gearbox, wheels, on the WLTC drive cycle.

Plain idea: an EV is a chain of energy converters.

    battery --> inverter + motor --> gearbox --> wheels --> car
    (chemical    (electric to         (speed down,  (torque to   (speed,
     to electric) rotating)            torque up)    force)       distance)

Each box loses a little energy as heat. Run the chain along a standard test
drive (the WLTC, Worldwide harmonised Light vehicles Test Cycle, the one
behind most European range figures) and you get the numbers an EV team
lives by: Wh per km, state of charge (SOC), how much braking energy came back
(regeneration), and a range estimate.

Parts:
  A  the battery as an equivalent circuit: open-circuit voltage + resistors + a capacitor
  B  the motor's efficiency map: a 2-D lookup table, like Simulink's 2-D Lookup Table block
  C  forward simulation: a driver model (PI + feedforward) follows the WLTC every 20 ms
  D  energy audit: where every kWh went; the books must balance
  E  cross-check with a quick backward (quasi-static) calculation

All car numbers are typical made-up values for a mid-size EV, not one real car.
Run:  python3 lab5_ev/lab5_ev.py
"""
import csv
import math
import pathlib
import sys
from dataclasses import dataclass

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np                                  # noqa: E402

from common.check import Checker, heading, out_dir  # noqa: E402
from common.plotstyle import AQUA, BLUE, GREEN, MAGENTA, MUTED, ORANGE, RED, TARGET, VIOLET, YELLOW, plt, save  # noqa: E402,E501

chk = Checker("lab5")
OUT = out_dir()
HERE = pathlib.Path(__file__).resolve().parent
G = 9.81


@dataclass(frozen=True)
class Ev:
    mass_kg: float = 1800.0            # car + driver; the battery alone is about 400 kg
    drag_area_m2: float = 0.27 * 2.35  # Cd 0.27, frontal area 2.35 m^2
    rolling_coeff: float = 0.009       # low-rolling-resistance EV tyres
    air_density: float = 1.2
    wheel_radius_m: float = 0.33
    gear_ratio: float = 9.0            # one fixed gear: the motor spins 9 times per wheel turn
    gear_eff: float = 0.97
    motor_max_torque_nm: float = 310.0
    motor_max_power_w: float = 150e3
    motor_max_rpm: float = 16000.0
    aux_power_w: float = 300.0         # electronics and pumps; no heating or air conditioning
    cells_series: int = 96             # 96 cells in a row: about 355 V
    capacity_ah: float = 170.0
    r0_ohm: float = 0.10               # instant resistance of the whole pack
    r1_ohm: float = 0.05               # slow resistance (chemistry catching up) ...
    c1_farad: float = 1000.0           # ... with this capacitor: a 50 s time constant
    max_charge_w: float = 70e3         # most power the battery accepts while regenerating
    soc_start: float = 0.90


EV = Ev()
# Open-circuit voltage of one cell against state of charge: a typical lithium-ion (NMC) shape.
SOC_PTS = [0.00, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 1.00]
OCV_PTS = [3.00, 3.30, 3.45, 3.55, 3.62, 3.68, 3.74, 3.82, 3.91, 4.00, 4.08, 4.18]


def ocv(soc):
    return EV.cells_series * float(np.interp(soc, SOC_PTS, OCV_PTS))


def pack_energy_wh(soc_from, soc_to):
    """Energy = charge x voltage, added up slice by slice (trapezoid rule) along the OCV curve."""
    s = np.linspace(soc_to, soc_from, 2001)
    volts = np.array([ocv(x) for x in s])
    return EV.capacity_ah * float(np.sum((volts[1:] + volts[:-1]) / 2 * np.diff(s)))


def road_load(v, p=EV):
    """Air drag and tyre rolling resistance at speed v (flat road)."""
    return 0.5 * p.air_density * p.drag_area_m2 * v * v + (p.rolling_coeff * p.mass_kg * G if v > 0.01 else 0.0)


# ---------------------------------------------------------------------------
heading("Part A - the battery as an equivalent circuit")
#   OCV(SOC) --R0--+--R1--+--  terminal voltage V = OCV - I*R0 - V1
#                  +--C1--+    V1 = the slow drop across R1||C1
w_full = pack_energy_wh(1.0, 0.0)
print(f"  {EV.cells_series} cells in series, {EV.capacity_ah:.0f} Ah: open-circuit voltage "
      f"{ocv(0.0):.0f} V empty, {ocv(0.5):.0f} V half, {ocv(1.0):.0f} V full")
print(f"  energy stored from full to empty: {w_full / 1000:.1f} kWh")


def battery_current(p_w, soc, v1):
    """Current for a power demand: P = (OCV - V1) I - R0 I^2, the smaller root of that quadratic.
    A positive current discharges. (A loop with no memory, solved by algebra instead of a delay.)"""
    e = ocv(soc) - v1
    disc = e * e - 4 * EV.r0_ohm * p_w
    if disc < 0:
        raise RuntimeError("power demand above what the battery can give")
    return (e - math.sqrt(disc)) / (2 * EV.r0_ohm)


i_100kw = battery_current(100e3, 0.9, 0.0)
v_100kw = ocv(0.9) - i_100kw * EV.r0_ohm
print(f"  100 kW at 90 % SOC: {i_100kw:.0f} A, terminal voltage sags from {ocv(0.9):.0f} V to {v_100kw:.0f} V")
chk.near("pack stores about 61 kWh", w_full / 1000, 61.0, 1.0, " kWh")
chk.near("power = terminal voltage x current", v_100kw * i_100kw, 100e3, 1.0, " W")


# ---------------------------------------------------------------------------
heading("Part B - the motor's efficiency map (a 2-D lookup table)")
W_MAX = EV.motor_max_rpm * 2 * math.pi / 60


def motor_loss_w(w, t):
    """Loss model: copper (current^2, so torque^2) + iron (grows with speed) + windage (speed^3) + inverter."""
    return 0.08 * t * t + 1.5 * w + 1.5e-6 * w ** 3 + 300.0


def max_torque(w):
    """Full torque up to the base speed, then constant power: T = P / w."""
    return EV.motor_max_torque_nm if w * EV.motor_max_torque_nm <= EV.motor_max_power_w \
        else EV.motor_max_power_w / w


class Map2D:
    """Bilinear interpolation in a table: what a 2-D Lookup Table block (and the C code it generates) does.
    Java bridge: a double[][] plus a get(x, y) that blends the four nearest cells."""

    def __init__(self, xs, ys, table):
        self.xs, self.ys, self.t = list(xs), list(ys), table

    @staticmethod
    def _find(axis, v):
        v = min(max(v, axis[0]), axis[-1])
        i = min(int(np.searchsorted(axis, v, side="right")) - 1, len(axis) - 2)
        return i, (v - axis[i]) / (axis[i + 1] - axis[i])

    def __call__(self, x, y):
        i, fx = self._find(self.xs, x)
        j, fy = self._find(self.ys, y)
        t = self.t
        return ((1 - fx) * (1 - fy) * t[i][j] + fx * (1 - fy) * t[i + 1][j]
                + (1 - fx) * fy * t[i][j + 1] + fx * fy * t[i + 1][j + 1])


SPEED_AX = np.linspace(0.0, W_MAX, 41)            # rad/s
TORQUE_AX = np.linspace(-310.0, 310.0, 63)        # N m (negative = regenerating)
LOSS_MAP = Map2D(SPEED_AX, TORQUE_AX, [[motor_loss_w(w, t) for t in TORQUE_AX] for w in SPEED_AX])
grid_w, grid_t = np.meshgrid(np.linspace(50, W_MAX, 120), np.linspace(5, 310, 120))
eff = np.vectorize(lambda w, t: (w * t) / (w * t + motor_loss_w(w, t)) if t <= max_torque(w) + 1e-9 else np.nan)(grid_w, grid_t)  # noqa: E501
best = np.nanargmax(eff)
print(f"  table: {len(SPEED_AX)} speeds x {len(TORQUE_AX)} torques; best efficiency {np.nanmax(eff) * 100:.1f} % "
      f"at {grid_w.flat[best] * 60 / 2 / math.pi:.0f} rpm, {grid_t.flat[best]:.0f} N m")
print(f"  base speed (full torque ends) {EV.motor_max_power_w / EV.motor_max_torque_nm * 60 / 2 / math.pi:.0f} rpm"
      f" = {EV.motor_max_power_w / EV.motor_max_torque_nm / EV.gear_ratio * EV.wheel_radius_m * 3.6:.0f} km/h")
probe = LOSS_MAP(600.0, 100.0)
chk.near("lookup table reproduces the loss model between grid points", probe, motor_loss_w(600.0, 100.0),
         0.01 * motor_loss_w(600.0, 100.0), " W")
chk.true("peak motor efficiency is realistic (93 to 97 %)", 0.93 < np.nanmax(eff) < 0.97,
         f"{np.nanmax(eff) * 100:.1f} %")


# ---------------------------------------------------------------------------
heading("Part C - forward simulation of the WLTC (1800 s, 23.3 km)")
with open(HERE / "wltc_class3b.csv") as f:
    rows = [r for r in csv.reader(line for line in f if not line.startswith("#"))][1:]
cyc_t = np.array([float(r[0]) for r in rows])
cyc_v = np.array([float(r[1]) for r in rows]) / 3.6
cyc_dist = np.sum((cyc_v[1:] + cyc_v[:-1]) / 2)
print(f"  cycle: {len(cyc_t)} points, {cyc_dist / 1000:.3f} km, top speed {cyc_v.max() * 3.6:.1f} km/h")

ACC_T = cyc_t[:-1] + 0.5                 # the cycle's accelerations, placed mid-second
ACC_V = np.diff(cyc_v)
DT = 0.02
KP_DRV, KI_DRV = 2500.0, 250.0       # driver PI: newtons per (m/s) of error, and per (m/s * s)
r, gr, eta, m = EV.wheel_radius_m, EV.gear_ratio, EV.gear_eff, EV.mass_kg


def regen_fade(v):
    """Regeneration fades out below 8 km/h; the friction brakes stop the car."""
    return min(1.0, max(0.0, (v * 3.6 - 3.0) / 5.0))


n = int(round(cyc_t[-1] / DT))
v, soc, v1, integ = 0.0, EV.soc_start, 0.0, 0.0
E = dict(chem=0.0, term=0.0, r0=0.0, rc=0.0, aux=0.0, motor_loss=0.0, shaft=0.0, gear_loss=0.0,
         wheel=0.0, aero=0.0, roll=0.0, fric=0.0, regen_term=0.0)
log = np.zeros((n, 9))    # t, v_ref, v, torque, motor rpm, current, terminal V, soc, ocv
for k in range(n):
    t = k * DT
    v_ref = float(np.interp(t, cyc_t, cyc_v))
    a_ref = float(np.interp(t, ACC_T, ACC_V))         # smoothed: per-second accelerations, blended

    # driver: feedforward (the force the cycle needs) + PI on the speed error
    err = v_ref - v
    integ += KI_DRV * err * DT
    f_req = m * a_ref + road_load(v_ref) + KP_DRV * err + integ

    w = gr * v / r
    if f_req >= 0:                                       # drive
        torque = min(f_req * r / (gr * eta), max_torque(w))
        f_motor = torque * gr * eta / r
        f_fric = 0.0
    else:                                                # brake: motor first (regen), then friction
        t_regen = max(f_req * r * eta / gr, -max_torque(w)) * regen_fade(v)
        if w > 1.0:                                      # respect the battery's charge limit
            t_regen = max(t_regen, -EV.max_charge_w / w)
        torque = t_regen
        f_motor = torque * gr / (eta * r)
        f_fric = f_req - f_motor
    if v_ref < 0.01 and v < 0.05 and f_req <= 0:         # parked: motor off, brakes hold
        torque, f_motor, f_fric = 0.0, 0.0, 0.0

    f_aero = 0.5 * EV.air_density * EV.drag_area_m2 * v * v
    f_roll = EV.rolling_coeff * m * G if v > 0.01 else 0.0
    v_new = v + (f_motor + f_fric - f_aero - f_roll) / m * DT
    if v_new < 0.0:                                      # brakes stop the car exactly at zero
        v_new = 0.0
        f_fric = m * (0.0 - v) / DT - f_motor + f_aero + f_roll
    v_avg = 0.5 * (v + v_new)
    w_avg = gr * v_avg / r

    p_shaft = torque * w_avg
    loss = LOSS_MAP(w_avg, torque) if (torque != 0.0 or w_avg > 1.0) else 0.0
    p_elec = p_shaft + loss
    p_batt = p_elec + EV.aux_power_w
    current = battery_current(p_batt, soc, v1)
    e_ocv = ocv(soc)
    v_term = e_ocv - v1 - current * EV.r0_ohm

    # energy book-keeping (joules), with average speed so work = force x distance exactly
    E["chem"] += e_ocv * current * DT
    E["term"] += p_batt * DT
    E["r0"] += current ** 2 * EV.r0_ohm * DT
    E["rc"] += v1 * current * DT
    E["aux"] += EV.aux_power_w * DT
    E["motor_loss"] += loss * DT
    E["shaft"] += p_shaft * DT
    E["wheel"] += f_motor * v_avg * DT
    E["gear_loss"] += (p_shaft - f_motor * v_avg) * DT
    E["aero"] += f_aero * v_avg * DT
    E["roll"] += f_roll * v_avg * DT
    E["fric"] += -f_fric * v_avg * DT
    if p_batt < 0:
        E["regen_term"] += -p_batt * DT

    # battery states: SOC counts charge; V1 relaxes toward I*R1 with time constant R1*C1
    tau1 = EV.r1_ohm * EV.c1_farad
    decay = math.exp(-DT / tau1)
    v1 = v1 * decay + current * EV.r1_ohm * (1 - decay)
    soc -= current * DT / (3600.0 * EV.capacity_ah)
    v = v_new
    log[k] = (t + DT, v_ref, v, torque, w_avg * 60 / 2 / math.pi, current, v_term, soc, e_ocv)

dist_m = np.sum(log[:, 2]) * DT
spd_err = np.abs(log[:, 2] - log[:, 1]) * 3.6
wh_km_term = E["term"] / 3600 / (dist_m / 1000)
wh_km_chem = E["chem"] / 3600 / (dist_m / 1000)
rng_km = w_full / wh_km_chem
print(f"  driven {dist_m / 1000:.3f} km; speed error within 2 km/h for {np.mean(spd_err < 2) * 100:.2f} % "
      f"of the time (largest {spd_err.max():.2f} km/h)")
print(f"  SOC {EV.soc_start * 100:.0f} % -> {soc * 100:.1f} %; battery current {log[:, 5].min():.0f} A to "
      f"{log[:, 5].max():.0f} A; terminal voltage {log[:, 6].min():.0f} V to {log[:, 6].max():.0f} V")
print(f"  consumption at the battery terminals {wh_km_term:.0f} Wh/km, from the chemistry {wh_km_chem:.0f} Wh/km")
print(f"  regeneration pushed {E['regen_term'] / 3.6e6:.2f} kWh back into the battery")
print(f"  simple range estimate: {w_full / 1000:.1f} kWh / {wh_km_chem:.0f} Wh/km = {rng_km:.0f} km")
chk.near("distance driven matches the cycle", dist_m / 1000, cyc_dist / 1000, 0.005 * cyc_dist / 1000, " km")
chk.more("driver stays within the WLTP +/-2 km/h band 99 % of the time", np.mean(spd_err < 2) * 100, 99.0, " %")
chk.true("consumption is in the range real mid-size EVs show (120 to 200 Wh/km)", 120 < wh_km_term < 200,
         f"{wh_km_term:.0f} Wh/km")
amp_hours = np.sum(log[:, 5]) * DT / 3600
chk.near("SOC drop = amp-hours used / capacity (coulomb counting)", (EV.soc_start - soc) * 100,
         amp_hours / EV.capacity_ah * 100, 1e-6, " %")


# ---------------------------------------------------------------------------
heading("Part D - energy audit: every joule accounted for")
ke_end = 0.5 * m * v * v
battery_side = E["term"] + E["r0"] + E["rc"]
car_side = E["aero"] + E["roll"] + E["fric"] + ke_end
chain = E["aux"] + E["motor_loss"] + E["gear_loss"] + E["wheel"]
print(f"  chemistry gave {E['chem'] / 3.6e6:.3f} kWh = terminals {E['term'] / 3.6e6:.3f} + R0 "
      f"{E['r0'] / 3.6e6:.3f} + R1/C1 {E['rc'] / 3.6e6:.3f}")
print(f"  terminals {E['term'] / 3.6e6:.3f} kWh = aux {E['aux'] / 3.6e6:.3f} + motor/inverter loss "
      f"{E['motor_loss'] / 3.6e6:.3f} + gearbox loss {E['gear_loss'] / 3.6e6:.3f} + wheels {E['wheel'] / 3.6e6:.3f}")
print(f"  wheels {E['wheel'] / 3.6e6:.3f} kWh = air {E['aero'] / 3.6e6:.3f} + tyres {E['roll'] / 3.6e6:.3f} + "
      f"friction brakes {E['fric'] / 3.6e6:.3f} + motion left {ke_end / 3.6e6:.3f}")
chk.less("battery side balances", abs(battery_side - E["chem"]) / E["chem"] * 100, 1e-6, " %")
chk.less("powertrain chain balances", abs(chain - E["term"]) / E["term"] * 100, 1e-6, " %")
chk.less("car side balances (work = energy)", abs(car_side - E["wheel"]) / E["wheel"] * 100, 0.01, " %")
parts = [("Air drag", E["aero"], BLUE), ("Tyre rolling", E["roll"], AQUA),
         ("Friction brakes", E["fric"], RED), ("Motor and inverter", E["motor_loss"], ORANGE),
         ("Gearbox", E["gear_loss"], YELLOW), ("Battery resistance", E["r0"] + E["rc"], VIOLET),
         ("Auxiliaries", E["aux"], MAGENTA)]
total = sum(p[1] for p in parts) + ke_end
for name, val, _ in parts:
    print(f"    {name:20s} {val / 3.6e6:6.3f} kWh  {val / total * 100:5.1f} %")
chk.near("the parts add up to what the chemistry gave", total, E["chem"], 1e-6 * E["chem"], " J")

# ---------------------------------------------------------------------------
heading("Part E - cross-check: the quick backward calculation (one step per second, no driver)")
soc_b, e_term_b = EV.soc_start, 0.0
for i in range(len(cyc_t) - 1):
    va = 0.5 * (cyc_v[i] + cyc_v[i + 1])
    acc = cyc_v[i + 1] - cyc_v[i]
    f = m * acc + road_load(va)
    w = gr * va / r
    if f >= 0:
        tq = f * r / (gr * eta)
    else:
        tq = max(f * r * eta / gr, -max_torque(w)) * regen_fade(va)
        if w > 1.0:
            tq = max(tq, -EV.max_charge_w / w)
    if va < 0.01:
        tq = 0.0
    p = tq * w + (LOSS_MAP(w, tq) if (tq != 0.0 or w > 1.0) else 0.0) + EV.aux_power_w
    e_term_b += p
wh_km_b = e_term_b / 3600 / (cyc_dist / 1000)
print(f"  backward model: {wh_km_b:.0f} Wh/km at the terminals (forward simulation: {wh_km_term:.0f} Wh/km)")
chk.near("backward and forward models agree within 3 %", wh_km_b, wh_km_term, 0.03 * wh_km_term, " Wh/km")


# ---------------------------------------------------------------------------
fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 5.4), sharex=True, gridspec_kw={"height_ratios": [1.7, 1]})
a1.plot(log[:, 0], log[:, 1] * 3.6, color=TARGET, lw=1, ls="--", label="WLTC target")
a1.plot(log[:, 0], log[:, 2] * 3.6, color=BLUE, lw=1.2, label="simulated car")
for x0, x1, name in ((0, 589, "low"), (589, 1022, "medium"), (1022, 1477, "high"), (1477, 1800, "extra high")):
    a1.text((x0 + x1) / 2, 136, name, ha="center", color=MUTED, fontsize=9)
a1.set(ylabel="speed (km/h)", ylim=(0, 145),
       title=f"WLTC: {wh_km_term:.0f} Wh/km, SOC {EV.soc_start * 100:.0f} % to {soc * 100:.1f} %")
a1.legend(loc="upper left", fontsize=9)
a2.plot(log[:, 0], log[:, 7] * 100, color=ORANGE)
a2.set(xlabel="time (s)", ylabel="SOC (%)")
fig.tight_layout()
save(fig, OUT, "lab5_wltc.png")

fig, ax = plt.subplots(figsize=(8, 4.6))
rpm = grid_w * 60 / 2 / math.pi
cs = ax.contourf(rpm, grid_t, eff * 100, levels=[70, 80, 85, 88, 90, 92, 94, 95, 96],
                 cmap="Blues", extend="both")
fig.colorbar(cs, ax=ax, label="efficiency (%)")
env_w = np.linspace(1, W_MAX, 300)
ax.plot(env_w * 60 / 2 / math.pi, [max_torque(x) for x in env_w], color="#191919", lw=1.5)
pts = log[::50]
drive = pts[:, 3] > 1
ax.scatter(pts[drive, 4], pts[drive, 3], s=6, color=ORANGE, alpha=0.6, label="WLTC operating points (driving)")
ax.grid(False)
ax.set(xlabel="motor speed (rpm)", ylabel="motor torque (N m)", ylim=(0, 330),
       title="Most of the WLTC runs at low torque, below the motor's sweet spot")
ax.legend(loc="upper right", fontsize=9)
save(fig, OUT, "lab5_motor_map.png")

fig, ax = plt.subplots(figsize=(8, 3.9))
names = [p[0] for p in parts][::-1]
vals = [p[1] / total * 100 for p in parts][::-1]
cols = [p[2] for p in parts][::-1]
ax.barh(names, vals, color=cols, height=0.6)
for y, val in enumerate(vals):
    ax.text(val + 0.5, y, f"{val:.1f} %", va="center", color="#191919")
ax.set(xlabel="share of the energy the battery chemistry gave (%)", xlim=(0, max(vals) + 8),
       title=f"Air drag takes {E['aero'] / total * 100:.0f} %; regeneration gave back "
             f"{E['regen_term'] / 3.6e6:.1f} kWh")
ax.grid(axis="y", visible=False)
ax.set_axisbelow(True)
save(fig, OUT, "lab5_energy.png")

sl = (log[:, 0] >= 1540) & (log[:, 0] <= 1640)
fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 4.6), sharex=True)
a1.plot(log[sl, 0], log[sl, 5], color=BLUE)
a1.axhline(0, color=TARGET, lw=1)
a1.set(ylabel="current (A)", title="Hard acceleration in the extra-high phase: the voltage sags, then recovers")
a2.plot(log[sl, 0], log[sl, 8], color=TARGET, ls="--", lw=1, label="open-circuit voltage")
a2.plot(log[sl, 0], log[sl, 6], color=ORANGE, label="terminal voltage")
lo_v, hi_v = log[sl, 6].min(), log[sl, 8].max()
a2.set(xlabel="time (s)", ylabel="voltage (V)", ylim=(lo_v - 0.45 * (hi_v - lo_v), hi_v + 2))
a2.legend(loc="lower center", ncol=2, fontsize=9)       # sits in the space left free under the curve
fig.tight_layout()
save(fig, OUT, "lab5_battery.png")

np.savetxt(pathlib.Path(OUT) / "lab5_wltc_log.csv", log[::50], delimiter=",", fmt="%.4f",
           header="time_s,v_ref_mps,v_mps,torque_nm,motor_rpm,current_a,terminal_v,soc,ocv_v", comments="")
sys.exit(chk.finish())
