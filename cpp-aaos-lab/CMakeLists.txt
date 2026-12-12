# CMakeLists.txt - builds every C++ lab of the module.
#
# Plain idea: CMake is Maven for C and C++. You list "targets" (programs and
# libraries) and what each one needs; CMake writes the real compiler commands.
#
#   cmake --preset debug            # configure (like: mvn validate)
#   cmake --build --preset debug    # compile   (like: mvn compile)
#   ctest --preset debug            # run tests (like: mvn test)
#
# Other presets: asan (AddressSanitizer + UBSan), tsan (ThreadSanitizer),
# release (-O2). See CMakePresets.json.
cmake_minimum_required(VERSION 3.22)
project(cpp_aaos_lab LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)           # MISRA C++:2023 targets C++17
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)        # -std=c++17, not the GNU dialect
set(CMAKE_C_STANDARD 11)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON) # compile_commands.json, read by clang-tidy
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Debug)        # -g: keep debug info for gdb and valgrind
endif()

option(SANITIZE "Build with AddressSanitizer + UndefinedBehaviorSanitizer" OFF)
option(TSAN "Build with ThreadSanitizer" OFF)
if(SANITIZE)
  add_compile_options(-fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=undefined)
  add_link_options(-fsanitize=address,undefined)
endif()
if(TSAN)
  add_compile_options(-fsanitize=thread -fno-omit-frame-pointer)
  add_link_options(-fsanitize=thread)
endif()

# Both the old C code and the new C++ code must do the same arithmetic steps,
# so the back-to-back test can demand bit-identical results. Without this,
# a compiler may fuse a*b+c into one instruction on some CPUs (ARM64).
add_compile_options(-ffp-contract=off)

# The virtual-ecu project (the C code we port). Default: the folder next to this one.
set(VECU_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../virtual-ecu" CACHE PATH "Path to the virtual-ecu project")
if(NOT EXISTS "${VECU_DIR}/ecu/app/pid.c")
  message(FATAL_ERROR "virtual-ecu not found at ${VECU_DIR}. Pass -DVECU_DIR=/path/to/virtual-ecu")
endif()

# GoogleTest: the JUnit of C++. Ubuntu: sudo apt install libgtest-dev
find_package(GTest QUIET)
if(NOT GTest_FOUND)
  include(FetchContent)
  FetchContent_Declare(googletest URL https://github.com/google/googletest/archive/refs/tags/v1.14.0.tar.gz)
  FetchContent_MakeAvailable(googletest)
  add_library(GTest::gtest_main ALIAS gtest_main)
endif()
include(GoogleTest)
enable_testing()

# Warnings we treat as errors in our own C++ code. Many automotive teams do this.
set(LAB_WARNINGS -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Wsign-conversion
    -Wold-style-cast -Wnon-virtual-dtor -Woverloaded-virtual -Werror)
function(lab_strict target)
  target_compile_options(${target} PRIVATE $<$<COMPILE_LANGUAGE:CXX>:${LAB_WARNINGS}>)
endfunction()

add_subdirectory(lab1_classes)
add_subdirectory(lab2_raii)
add_subdirectory(lab3_templates)
add_subdirectory(lab4_vecu_port)
add_subdirectory(lab5_debug)
add_subdirectory(lab6_rules)
add_subdirectory(lab7_minivhal)
add_subdirectory(lab8_carapi_java)
