"""
design.py - the cruise-control PI design from Lab 3, kept in one place for Labs 6 and 7.

Lab 2 linearised the car around 80 km/h: speed/throttle = K / ((T s + 1)(0.3 s + 1)).
Lab 3 placed the closed-loop poles at zeta = 1, wn = 0.5 rad/s (ignoring the fast engine lag):
    Kp = (2 zeta wn T - 1) / K        Ki = wn^2 T / K
"""
from .vehicle import KPH_PER_MPS, CarParams

P = CarParams()
V0 = 80 / KPH_PER_MPS                              # operating point, m/s
B_DRAG = P.air_density * P.drag_area_m2 * V0       # slope of the drag curve at 80 km/h, N per m/s
K = KPH_PER_MPS * (P.max_drive_force_n / 100.0) / B_DRAG   # 10.23 km/h per % throttle
T = P.mass_kg / B_DRAG                             # 85.2 s
ZETA, WN = 1.0, 0.5
KP = (2 * ZETA * WN * T - 1) / K                   # 8.2356 % per km/h
KI = WN ** 2 * T / K                               # 2.0833 % per km/h per s
