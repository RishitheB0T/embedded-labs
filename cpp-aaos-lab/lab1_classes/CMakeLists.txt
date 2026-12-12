# Lab 1: classes, objects as values, references, pointers.
add_executable(vehicle_demo vehicle.cpp)
lab_strict(vehicle_demo)

# The test runs the program and compares its output with the expected text.
add_test(NAME lab1_vehicle_output
         COMMAND ${CMAKE_COMMAND} -DPROG=$<TARGET_FILE:vehicle_demo>
                 -DEXPECTED=${CMAKE_CURRENT_SOURCE_DIR}/expected_cpp.txt
                 -P ${CMAKE_SOURCE_DIR}/cmake/compare_output.cmake)
