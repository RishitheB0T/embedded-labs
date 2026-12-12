// bug_uninit.cpp - reading a variable that was never given a value.
//
// Story: a filter class sets its last value only in one constructor branch.
// A double that nobody initialised holds whatever bytes were there before.
// Java sets every field to 0 for you; C++ does not (for plain members).
//
// Catch it with: valgrind ("Conditional jump or move depends on
// uninitialised value(s)"). The fix (-DFIXED): give every member a default
// (`double last_ = 0.0;`), as AUTOSAR and MISRA require.
#include <cstdio>
#include <cstdlib>

class SpeedFilter {
public:
    explicit SpeedFilter(bool warm_start) {
        if (warm_start) {
            last_ = 50.0;
        }
    }
    double update(double sample) {
        if (sample > last_ + 3.0) {  // a jump: hold the old value
            return last_;
        }
        last_ = sample;
        return sample;
    }

private:
#ifdef FIXED
    double last_ = 0.0;
#else
    double last_;
#endif
};

int main(int argc, char** /*argv*/) {
    SpeedFilter filter(argc > 5);  // with normal arguments: a cold start
    const double out = filter.update(1.5);
    std::printf("filtered speed %.1f km/h\n", out);
    return EXIT_SUCCESS;
}
