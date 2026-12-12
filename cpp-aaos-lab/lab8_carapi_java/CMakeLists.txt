# Lab 8: a Java client shaped like Android's Car API (plain javac, no Gradle needed).
find_package(Java 17 COMPONENTS Development Runtime QUIET)
if(Java_FOUND)
  add_test(NAME lab8.java_build_and_selftest
           COMMAND bash -c "bash '${CMAKE_CURRENT_SOURCE_DIR}/build.sh' '${CMAKE_BINARY_DIR}/java' && '${Java_JAVA_EXECUTABLE}' -cp '${CMAKE_BINARY_DIR}/java' lab.app.SelfTest")
  set_tests_properties(lab8.java_build_and_selftest PROPERTIES PASS_REGULAR_EXPRESSION "RESULT: PASS")
  # The Java client against the real C++ server of lab 7 (UDP bus, no car needed).
  add_test(NAME lab8.java_live_with_vhal
           COMMAND bash ${CMAKE_CURRENT_SOURCE_DIR}/live_test.sh $<TARGET_FILE:vhal_server> ${CMAKE_BINARY_DIR}/java ${Java_JAVA_EXECUTABLE} 47113)
  set_tests_properties(lab8.java_live_with_vhal PROPERTIES
    DEPENDS lab8.java_build_and_selftest ENVIRONMENT "VCAN_BACKEND=udp" RUN_SERIAL TRUE TIMEOUT 60
    PASS_REGULAR_EXPRESSION "RESULT: PASS")
else()
  message(STATUS "lab8: no Java 17 or newer found, so the Java tests are skipped")
endif()
