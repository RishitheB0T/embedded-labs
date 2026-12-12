# Lab 6: automotive coding rules (AUTOSAR C++14, MISRA C++:2023) with clang-tidy.

# The bad file must still COMPILE (the rules are about safety, not syntax),
# so it gets ordinary warnings only. It is built as an object library so it
# appears in compile_commands.json for clang-tidy.
add_library(lab6_bad OBJECT speed_filter_bad.cpp)
target_compile_options(lab6_bad PRIVATE -Wno-conversion)

add_library(lab6_good STATIC speed_filter_good.cpp)
target_include_directories(lab6_good PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
lab_strict(lab6_good)

add_executable(test_rules test_good.cpp)
target_link_libraries(test_rules PRIVATE lab6_good GTest::gtest_main)
lab_strict(test_rules)
gtest_discover_tests(test_rules TEST_PREFIX "lab6.")

find_program(CLANG_TIDY NAMES clang-tidy clang-tidy-18)
find_package(Python3 COMPONENTS Interpreter)
if(CLANG_TIDY AND Python3_FOUND)
  add_test(NAME lab6.clang_tidy_rules
           COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/check_rules.py ${CMAKE_BINARY_DIR})
endif()
