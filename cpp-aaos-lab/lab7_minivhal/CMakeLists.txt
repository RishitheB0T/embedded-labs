# Lab 7: a mini Vehicle HAL (VHAL) in C++, fed by the virtual-ecu CAN bus.
#   minivhal      the library: property types, CAN -> property hardware layer, generic VHAL
#   vhal_server   the VHAL as a tiny TCP server (127.0.0.1:47110) for the Java app of lab 8
#   test_vhal     GoogleTests with a fake bus (no network needed)
add_library(minivhal STATIC src/types.cpp src/can_vehicle_hardware.cpp src/mini_vhal.cpp)
target_include_directories(minivhal PUBLIC include)
target_link_libraries(minivhal PUBLIC vecu_cpp)
lab_strict(minivhal)

add_executable(vhal_server src/vhal_server.cpp)
target_link_libraries(vhal_server PRIVATE minivhal)
lab_strict(vhal_server)

add_executable(test_vhal test/test_vhal.cpp)
target_include_directories(test_vhal PRIVATE ${CMAKE_SOURCE_DIR}/lab4_vecu_port/test)
target_link_libraries(test_vhal PRIVATE minivhal GTest::gtest_main)
lab_strict(test_vhal)
gtest_discover_tests(test_vhal TEST_PREFIX "lab7.")

# The server speaks its text protocol correctly (uses the UDP bus; no car needed).
find_package(Python3 COMPONENTS Interpreter QUIET)
if(Python3_Interpreter_FOUND)
  add_test(NAME lab7.server_protocol
           COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/test/server_smoke.py $<TARGET_FILE:vhal_server> 47111)
  set_tests_properties(lab7.server_protocol PROPERTIES ENVIRONMENT "VCAN_BACKEND=udp" TIMEOUT 30 RUN_SERIAL TRUE)
endif()
