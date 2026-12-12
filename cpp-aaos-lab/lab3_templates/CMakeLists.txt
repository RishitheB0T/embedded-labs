# Lab 3: templates (RingBuffer<T, N>), std::optional, constexpr, unit types.
add_executable(test_templates test_templates.cpp)
target_include_directories(test_templates PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(test_templates PRIVATE GTest::gtest_main)
lab_strict(test_templates)
gtest_discover_tests(test_templates TEST_PREFIX "lab3.")

# A test that PASSES when a file FAILS to compile: mixing km/h and m/s.
add_test(NAME lab3_units_misuse_fails
         COMMAND ${CMAKE_CXX_COMPILER} -std=c++17 -fsyntax-only
                 -I${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/units_misuse.cpp)
set_tests_properties(lab3_units_misuse_fails PROPERTIES WILL_FAIL TRUE)
