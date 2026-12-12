# compare_output.cmake - run PROG and compare what it prints with EXPECTED.
# Used by ctest: cmake -DPROG=... -DEXPECTED=... -P compare_output.cmake
execute_process(COMMAND ${PROG} OUTPUT_VARIABLE out RESULT_VARIABLE rc)
file(READ ${EXPECTED} want)
if(NOT rc EQUAL 0)
  message(FATAL_ERROR "${PROG} exited with ${rc}")
endif()
if(NOT out STREQUAL want)
  message(FATAL_ERROR "Output differs.\n--- got ---\n${out}--- expected ---\n${want}")
endif()
message(STATUS "output matches ${EXPECTED}")
