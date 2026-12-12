// lab6_rules/speed_filter_bad.cpp - it compiles, it works, and it breaks
// a dozen rules that automotive C++ teams enforce (AUTOSAR C++14 and
// MISRA C++:2023). Run the checker and read each finding next to its rule:
//     python3 lab6_rules/check_rules.py build/debug
// Then compare with speed_filter_good.cpp, which does the same job cleanly.
#include <cstdint>
#include <cstdlib>

enum GearPos { PARK, REVERSE, NEUTRAL, DRIVE };  // plain enum: converts to int silently

class Filter {
public:
    virtual ~Filter() {}
    virtual double apply(double v) { return v; }
};

class SpeedFilter : public Filter {
public:
    SpeedFilter(int n) {  // one-argument constructor, not explicit
        size = n;
        buf = (double*)malloc(sizeof(double) * n);  // C-style cast, malloc
        hist = new double[n];                       // naked new
        for (int i = 0; i < n; i++) {
            buf[i] = 0.0;
            hist[i] = 0.0;
        }
    }
    ~SpeedFilter() {  // a destructor, but no copy rules: copying this object frees twice
        free(buf);
        delete[] hist;
    }
    double apply(double v) {  // overrides Filter::apply without saying so
        buf[pos] = v;
        pos = (pos + 1) % size;
        if (count < size) count++;
        double sum = 0;
        for (int i = 0; i < count; i++) sum += buf[i];
        return sum / count;
    }

private:
    int size;
    double* buf;
    double* hist;
    int pos = 0;
    long count = 0;  // "long": how many bits? depends on the machine
};

int gear_to_android(int g) {
    switch (g) {      // no default branch
        case PARK:
            return 4;  // magic number: what is 4?
        case DRIVE:
            return 8;
    }
    return 0;
}

bool try_send();

int send_with_retry(int tries) {
again:
    if (!try_send() && --tries > 0) goto again;  // goto
    return tries;
}

uint8_t speed_to_byte(double kph) {
    int raw = kph * 2;  // double to int: the fraction is cut silently
    return raw;         // int to uint8_t: values above 255 wrap silently
}
