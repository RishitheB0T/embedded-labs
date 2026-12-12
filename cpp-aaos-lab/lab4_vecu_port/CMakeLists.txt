# Lab 4: port the virtual-ecu cruise ECU from C to C++ and prove it is identical.

# ---- The ORIGINAL C code, compiled as C (for the back-to-back test) ----------
add_library(vecu_c_app STATIC
  ${VECU_DIR}/ecu/app/pid.c
  ${VECU_DIR}/ecu/app/cruise_control.c
  ${VECU_DIR}/plant/vehicle_model.c)
target_include_directories(vecu_c_app PUBLIC ${VECU_DIR}/ecu/app ${VECU_DIR}/ecu/rte ${VECU_DIR}/common ${VECU_DIR}/plant)
target_link_libraries(vecu_c_app PUBLIC m)

# The C virtual CAN bus (SocketCAN or UDP), wrapped by vecu::CanBus.
add_library(vecu_c_bus STATIC ${VECU_DIR}/common/can_bus.c ${VECU_DIR}/common/sim_clock.c)
target_include_directories(vecu_c_bus PUBLIC ${VECU_DIR}/common)

# ---- The C++ port -----------------------------------------------------------
add_library(vecu_cpp STATIC
  src/messages.cpp
  src/pid.cpp
  src/cruise_controller.cpp
  src/vehicle_model.cpp
  src/com.cpp
  src/scheduler.cpp
  src/can_bus.cpp)
target_include_directories(vecu_cpp PUBLIC include)
target_link_libraries(vecu_cpp PUBLIC vecu_c_bus)
lab_strict(vecu_cpp)

add_executable(ecu_cpp src/ecu_main.cpp)
target_link_libraries(ecu_cpp PRIVATE vecu_cpp)
lab_strict(ecu_cpp)

# ---- Tests ------------------------------------------------------------------
add_executable(test_vecu_port
  test/test_messages.cpp
  test/test_pid_cruise.cpp
  test/test_com.cpp
  test/test_sil.cpp)
target_include_directories(test_vecu_port PRIVATE test)
target_link_libraries(test_vecu_port PRIVATE vecu_cpp GTest::gtest_main)
lab_strict(test_vecu_port)
gtest_discover_tests(test_vecu_port TEST_PREFIX "lab4.")

add_executable(test_b2b test/test_b2b.cpp)
target_include_directories(test_b2b PRIVATE test)
target_link_libraries(test_b2b PRIVATE vecu_cpp vecu_c_app GTest::gtest_main)
lab_strict(test_b2b)
gtest_discover_tests(test_b2b TEST_PREFIX "lab4.")
