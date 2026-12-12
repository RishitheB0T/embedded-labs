# Lab 5: planted bugs and the tools that catch them.
#
# Each bug_X.cpp builds into:
#   bug_X              plain debug build: run it under gdb or valgrind
#   bug_X_fixed        the same file with -DFIXED
#   bug_X_<san>        built with a sanitizer (asan, tsan or ubsan)
#   bug_X_fixed_<san>  the fix, with the same sanitizer: must be clean
# ctest checks that every tool reports the planted bug and that every fix is clean.
if(SANITIZE OR TSAN)
  message(STATUS "lab5 makes its own sanitizer builds; skipped in this preset")
  return()
endif()

set(SAN_asan -fsanitize=address -fno-omit-frame-pointer)
set(SAN_tsan -fsanitize=thread -fno-omit-frame-pointer)
set(SAN_ubsan -fsanitize=undefined -fno-sanitize-recover=undefined)
set(FIND_asan "AddressSanitizer: heap-use-after-free|LeakSanitizer: detected memory leaks")
set(FIND_tsan "ThreadSanitizer: data race")
set(FIND_ubsan "runtime error: signed integer overflow")
set(CLEAN_REGEX "ERROR: AddressSanitizer|ERROR: LeakSanitizer|WARNING: ThreadSanitizer|runtime error")

function(planted_bug name san)
  add_executable(${name} ${name}.cpp)
  add_executable(${name}_fixed ${name}.cpp)
  target_compile_definitions(${name}_fixed PRIVATE FIXED)
  foreach(t ${name} ${name}_fixed)
    target_compile_options(${t} PRIVATE -O0 -Wall -Wextra)
  endforeach()
  add_test(NAME lab5.${name}_fixed_runs COMMAND ${name}_fixed)
  if(san)
    add_executable(${name}_${san} ${name}.cpp)
    add_executable(${name}_fixed_${san} ${name}.cpp)
    target_compile_definitions(${name}_fixed_${san} PRIVATE FIXED)
    foreach(t ${name}_${san} ${name}_fixed_${san})
      target_compile_options(${t} PRIVATE -O0 ${SAN_${san}})
      target_link_options(${t} PRIVATE ${SAN_${san}})
    endforeach()
    # TSan needs a fixed memory layout on newer kernels: setarch -R turns off
    # address randomisation for this one process (see the README).
    if(san STREQUAL "tsan")
      set(prefix setarch ${CMAKE_SYSTEM_PROCESSOR} -R)
    else()
      set(prefix "")
    endif()
    add_test(NAME lab5.${name}_${san}_finds_bug COMMAND ${prefix} $<TARGET_FILE:${name}_${san}>)
    set_tests_properties(lab5.${name}_${san}_finds_bug PROPERTIES PASS_REGULAR_EXPRESSION "${FIND_${san}}")
    add_test(NAME lab5.${name}_fixed_${san}_clean COMMAND ${prefix} $<TARGET_FILE:${name}_fixed_${san}>)
    set_tests_properties(lab5.${name}_fixed_${san}_clean PROPERTIES FAIL_REGULAR_EXPRESSION "${CLEAN_REGEX}")
  endif()
endfunction()

planted_bug(bug_dangling asan)
planted_bug(bug_leak asan)
planted_bug(bug_cycle asan)
planted_bug(bug_race tsan)
planted_bug(bug_overflow ubsan)
planted_bug(bug_uninit "")

# valgrind needs no special build: it runs the plain debug program on a
# simulated CPU and watches every memory access (about 20 to 50 times slower).
find_program(VALGRIND valgrind)
if(VALGRIND)
  set(VG ${VALGRIND} --error-exitcode=9 --leak-check=full --errors-for-leak-kinds=definite)
  add_test(NAME lab5.valgrind_finds_dangling COMMAND ${VG} $<TARGET_FILE:bug_dangling>)
  set_tests_properties(lab5.valgrind_finds_dangling PROPERTIES PASS_REGULAR_EXPRESSION "Invalid read of size")
  add_test(NAME lab5.valgrind_finds_leak COMMAND ${VG} $<TARGET_FILE:bug_leak>)
  set_tests_properties(lab5.valgrind_finds_leak PROPERTIES PASS_REGULAR_EXPRESSION "definitely lost: [1-9]")
  add_test(NAME lab5.valgrind_finds_uninit COMMAND ${VG} $<TARGET_FILE:bug_uninit>)
  set_tests_properties(lab5.valgrind_finds_uninit PROPERTIES PASS_REGULAR_EXPRESSION "depends on uninitialised value")
  foreach(fixed bug_dangling_fixed bug_leak_fixed bug_uninit_fixed bug_cycle_fixed)
    add_test(NAME lab5.valgrind_clean_${fixed} COMMAND ${VG} $<TARGET_FILE:${fixed}>)
  endforeach()
endif()
