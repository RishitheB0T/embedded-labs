# Lab 2: RAII, destructors, unique_ptr, shared_ptr, weak_ptr, move.
add_executable(lifetime lifetime.cpp)
lab_strict(lifetime)
add_test(NAME lab2_lifetime_output
         COMMAND ${CMAKE_COMMAND} -DPROG=$<TARGET_FILE:lifetime>
                 -DEXPECTED=${CMAKE_CURRENT_SOURCE_DIR}/expected.txt
                 -P ${CMAKE_SOURCE_DIR}/cmake/compare_output.cmake)
