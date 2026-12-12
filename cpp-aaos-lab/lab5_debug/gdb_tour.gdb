# gdb_tour.gdb - a guided gdb session on the C++ cruise controller (lab 4).
#
# Run it (from the lab folder, after building the debug preset):
#   gdb -batch -x lab5_debug/gdb_tour.gdb --args \
#       build/debug/lab4_vecu_port/test_vecu_port --gtest_filter=Sil.AcceleratesToSetSpeedWithoutOvershoot
# Or type the same commands yourself after `gdb --args ...`.
set pagination off
set print pretty on
set confirm off

echo \n=== 1. Stop the first time the PID runs ===\n
break vecu::Pid::update
run

echo \n=== 2. Who called us? (the backtrace, newest call first) ===\n
bt 3

echo \n=== 3. The arguments, then the whole object (*this) ===\n
info args
print *this

echo \n=== 4. Run to the end of update() and see what it returned ===\n
finish

echo \n=== 5. finish left us in the caller, CruiseController::step. Look around ===\n
print state_
print target_kph_
print in

echo \n=== 6. Conditional breakpoint: stop the first time the car passes 79.5 km/h ===\n
delete
break vecu::Pid::update if measurement > 79.5
continue
print measurement
print integral_
up
print target_kph_
print cal_.ramp_kph_per_s

kill
quit
