1;  % marks this file as a script, so it can hold small helper functions
% lab_commands.m - the same numbers as Labs 1, 3, 4 and 6, typed the MATLAB way.
%
% Plain idea: in industry you will type commands like tf, step, feedback, margin,
% pid, c2d and ss into MATLAB. GNU Octave (free) has the same commands in its
% "control" package. This script repeats the key results of the Python labs
% with those commands, and checks that both tools agree.
%
% Run (from the module folder):
%   octave --no-gui -q octave/lab_commands.m
% Needs: octave and the control package (Ubuntu: sudo apt install octave octave-control)
%
% Java bridge: a transfer function object here is like a small immutable value
% class (think java.time.Duration): G*H, G+H and feedback(G, H) return NEW
% objects, they never change G.

pkg load control
format short g

global n_pass n_total
n_pass = 0; n_total = 0;

function check_near(name, value, expected, tol, unit)
  global n_pass n_total
  n_total = n_total + 1;
  ok = abs(value - expected) <= tol;
  if ok, word = 'PASS'; n_pass = n_pass + 1; else, word = 'FAIL'; end
  printf('[octave] %s  %s: %.5g (expected %.5g +/- %.3g%s)\n', word, name, value, expected, tol, unit);
end

function check_true(name, ok)
  global n_pass n_total
  n_total = n_total + 1;
  if ok, word = 'PASS'; n_pass = n_pass + 1; else, word = 'FAIL'; end
  printf('[octave] %s  %s\n', word, name);
end

function pct = overshoot_pct(y, final)
  pct = max(0, (max(y) - final) / final * 100);
end

s = tf('s');   % "s" as an object: now you can type transfer functions like formulas

% ---------------------------------------------------------------------------
disp(''); disp('Lab 1 - transfer functions, poles, feedback, stability');
% The engine lag: follows its input, 63 % of the way after 0.3 s.
engine = 1 / (0.3*s + 1);
t = (0:0.001:3)';
y = step(engine, t);
check_near('engine lag pole = -1/tau', pole(engine), -1/0.3, 1e-6, ' 1/s');
check_near('step response after one time constant', interp1(t, y, 0.3), 0.6321, 0.001, '');
check_near('step response after three time constants', interp1(t, y, 0.9), 0.9502, 0.001, '');

% Cruise loop from blocks: P gain -> engine lag -> car (an integrator, 0.12 km/h per s per %).
car = 0.12 / s;
for kp = [20 100]
  loop = feedback(kp * engine * car, 1);        % negative feedback, like MATLAB
  [wn, zeta] = damp(loop);                       % natural frequency and damping of each pole
  t = (0:0.001:12)';
  y = step(loop, t);
  predicted = 100 * exp(-zeta(1) * pi / sqrt(1 - zeta(1)^2));
  printf('  Kp = %3d: wn = %.2f rad/s, zeta = %.2f, overshoot %.1f %% (formula %.1f %%)\n', ...
         kp, wn(1), zeta(1), overshoot_pct(y, 1), predicted);
  check_near(sprintf('Kp = %d overshoot matches the formula', kp), overshoot_pct(y, 1), predicted, 0.3, ' %');
end

% Quarter car on its spring and damper, zeta = 0.3: x/F = 1/(m s^2 + c s + k).
m = 375; k = 20000; zeta = 0.3; c = 2 * zeta * sqrt(k * m);
body = 1 / (m*s^2 + c*s + k);
t = (0:0.0005:3)';
y = step(981 * body, t) * 1000;                  % a 100 kg passenger sits down, body sinks in mm
[~, ipk] = max(y);
check_near('suspension static sag', dcgain(981 * body) * 1000, 49.05, 0.01, ' mm');
check_near('suspension overshoot at zeta 0.3', overshoot_pct(y, 49.05), 37.23, 0.2, ' %');
check_near('suspension peak time', t(ipk), 0.451, 0.002, ' s');

% Stability: add a speed-sensor filter. The gain margin of the Kp = 1 loop IS the critical gain.
sensor = 1 / (0.1*s + 1);
[gm, pm, w_gm, w_pm] = margin(engine * car * sensor);
printf('  with the sensor filter: gain margin %.1f at %.2f rad/s -> the loop goes unstable past Kp = %.1f\n', gm, w_gm, gm);
check_near('critical gain = gain margin (Routh-Hurwitz says 111.1)', gm, 111.1, 0.1, '');
check_near('it would oscillate at', w_gm, 5.774, 0.01, ' rad/s');
check_true('Kp = 90 is stable (all poles in the left half)', all(real(pole(feedback(90 * engine * car, sensor))) < 0));
check_true('Kp = 130 is unstable (a pole in the right half)', any(real(pole(feedback(130 * engine * car, sensor))) > 0));

% ---------------------------------------------------------------------------
disp(''); disp('Lab 3 - PI design, step response, margins with delay, Ziegler-Nichols');
% Lab 2's linear car at 80 km/h: speed/throttle = K / ((T s + 1)(0.3 s + 1)).
rho = 1.2; cda = 0.66; mass = 1500; fmax = 5000; v0 = 80 / 3.6;
B = rho * cda * v0;                 % slope of the drag force at 80 km/h, N per m/s
K = 3.6 * (fmax / 100) / B;         % km/h per % throttle
T = mass / B;                       % s
plant = K / ((T*s + 1) * (0.3*s + 1));
kp = (2 * 1 * 0.5 * T - 1) / K;     % pole placement, zeta = 1, wn = 0.5 rad/s
ki = 0.5^2 * T / K;
C = pid(kp, ki);                    % MATLAB: C = pid(Kp, Ki)
printf('  K = %.3f km/h per %%, T = %.2f s, Kp = %.4f, Ki = %.4f\n', K, T, kp, ki);
check_near('designed Kp', kp, 8.2356, 1e-3, '');
check_near('designed Ki', ki, 2.0833, 1e-3, '');
t = (0:0.001:40)';
y = step(feedback(C * plant, 1), t);
check_near('step overshoot from the PI zero (Python: 17.92 %)', overshoot_pct(y, 1), 17.92, 0.1, ' %');

% Octave's tf has no time delay, so use a 2nd-order Pade approximation of e^(-0.1 s).
tau = 0.1;
delay = (1 - s*tau/2 + (s*tau)^2/12) / (1 + s*tau/2 + (s*tau)^2/12);
[gm, pm, w_gm, w_pm] = margin(C * plant * delay);
printf('  with 0.1 s delay: crossover %.2f rad/s, phase margin %.1f deg, gain margin %.1f dB\n', w_pm, pm, 20*log10(gm));
check_near('phase margin (Python: 54.2 deg)', pm, 54.2, 0.3, ' deg');
check_near('gain margin (Python: 19.8 dB)', 20*log10(gm), 19.8, 0.2, ' dB');
check_near('delay margin = PM / wc (Python: 0.97 s)', deg2rad(pm) / w_pm, 0.97, 0.02, ' s');
[ku, ~, w180] = margin(plant * delay);   % P-only loop: the gain margin is the ultimate gain
printf('  Ziegler-Nichols: Ku = %.1f, Tu = %.2f s\n', ku, 2*pi/w180);
check_near('ultimate gain Ku (Python: 88.0)', ku, 88.0, 0.5, '');
check_near('ultimate period Tu (Python: 1.15 s)', 2*pi/w180, 1.15, 0.01, ' s');

% ---------------------------------------------------------------------------
disp(''); disp('Lab 6 - discretise the PI for a 10 ms ECU task');
Cd = c2d(C, 0.01, 'tustin');           % MATLAB: c2d(C, Ts, 'tustin')
[num, den] = tfdata(Cd, 'v');
printf('  Tustin PI: u[k] = u[k-1] + %.5f e[k] %+.5f e[k-1]\n', num(1), num(2));
check_near('b0 (Python: 8.24597)', num(1), 8.24597, 1e-4, '');
check_near('b1 (Python: -8.22514)', num(2), -8.22514, 1e-4, '');
check_true('denominator is z - 1 (an accumulator)', max(abs(den - [1 -1])) < 1e-12);
% Slowest stable task period: plant held between samples (zoh) + Tustin PI.
max_pole = @(ts) max(abs(pole(feedback(c2d(C, ts, 'tustin') * c2d(plant, ts, 'zoh'), 1))));
lo = 0.01; hi = 10;
for i = 1:40
  mid = (lo + hi) / 2;
  if max_pole(mid) < 1, lo = mid; else, hi = mid; end
end
printf('  the discrete loop goes unstable at Ts = %.2f s\n', (lo + hi)/2);
check_near('critical sample time (Python: 2.62 s)', (lo + hi)/2, 2.62, 0.01, ' s');

% ---------------------------------------------------------------------------
disp(''); disp('Lab 4 - bicycle model as a state-space object');
mb = 1500; Iz = 2900; lf = 1.2; lr = 1.6; Cf = 80000; Cr = 100000;
bike_A = @(v, cr) [-(Cf + cr)/(mb*v), (cr*lr - Cf*lf)/(mb*v) - v; ...
                   (cr*lr - Cf*lf)/(Iz*v), -(Cf*lf^2 + cr*lr^2)/(Iz*v)];
v = 80 / 3.6;
bike = ss(bike_A(v, Cr), [Cf/mb; Cf*lf/Iz], [0 1], 0);   % states: sideways speed, yaw rate
ev = eig(bike_A(v, Cr));
printf('  eigenvalues at 80 km/h: %.2f %+.2fj, %.2f %+.2fj\n', real(ev(1)), imag(ev(1)), real(ev(2)), imag(ev(2)));
check_near('eigenvalue real part at 80 km/h (Python: -5.58)', real(ev(1)), -5.58, 0.01, '');
check_near('steady yaw rate for 2 deg of steer (Python: 9.04 deg/s)', rad2deg(dcgain(bike) * deg2rad(2)), 9.04, 0.01, ' deg/s');
f = @(vk) max(real(eig(bike_A(vk / 3.6, 50000))));   % oversteer car: rear stiffness 50 kN/rad
lo = 50; hi = 250;
for i = 1:40
  mid = (lo + hi) / 2;
  if f(mid) < 0, lo = mid; else, hi = mid; end
end
check_near('oversteer car critical speed (Python: 130.1 km/h)', (lo + hi)/2, 130.1, 0.2, ' km/h');

% ---------------------------------------------------------------------------
printf('[octave] %d of %d checks passed\n', n_pass, n_total);
if n_pass ~= n_total
  exit(1);
end
