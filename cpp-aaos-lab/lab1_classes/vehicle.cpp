// lab1_classes/vehicle.cpp - a Java class, rewritten in C++.
//
// Read it next to Vehicle.java. Same story, one big surprise:
//   C++:  Vehicle b = a;   makes a COPY (two separate cars)
//   Java: Vehicle b = a;   makes a second NAME for the same car
//
// Memory hook: "C++ copies unless you write &. Java shares unless you clone()."
#include <iostream>
#include <string>
#include <utility>
#include <vector>

class Vehicle {
public:
    // Constructor. The part after the colon is the "member initializer list":
    // each field is built straight from these values (Java: this.name = name).
    Vehicle(std::string name, double mass_kg) : name_(std::move(name)), mass_kg_(mass_kg) {}

    // `const` after the brackets: this method promises not to change the object.
    // The compiler enforces it. Java has no keyword for this.
    double speed_kph() const { return speed_kph_; }
    double mass_kg() const { return mass_kg_; }
    const std::string& name() const { return name_; }

    void accelerate(double delta_kph) { speed_kph_ += delta_kph; }

private:
    std::string name_;
    double mass_kg_;
    double speed_kph_ = 0.0;  // default value, like a Java field initializer
};

// Four ways to hand an object to a function:
void by_value(Vehicle v) { v.accelerate(10.0); }        // gets a COPY: the caller sees nothing
void by_reference(Vehicle& v) { v.accelerate(10.0); }   // gets the ORIGINAL: the caller sees it
void by_pointer(Vehicle* v) {                           // gets the ADDRESS: may be null
    if (v != nullptr) {
        v->accelerate(10.0);
    }
}
double read_only(const Vehicle& v) { return v.speed_kph(); }  // no copy, no changes: the usual choice

int main() {
    Vehicle a{"ego", 1500.0};  // lives on the stack: no `new`, freed automatically at the closing }
    Vehicle b = a;             // COPY
    b.accelerate(50.0);
    std::cout << "1. after b.accelerate(50): a=" << a.speed_kph() << " b=" << b.speed_kph() << '\n';

    Vehicle& r = a;  // a reference: another name for a (this is how Java variables behave)
    r.accelerate(30.0);
    std::cout << "2. after r.accelerate(30): a=" << a.speed_kph() << '\n';

    by_value(a);
    std::cout << "3. after by_value(a):     a=" << a.speed_kph() << '\n';
    by_reference(a);
    std::cout << "4. after by_reference(a): a=" << a.speed_kph() << '\n';
    by_pointer(&a);
    std::cout << "5. after by_pointer(&a):  a=" << a.speed_kph() << '\n';
    std::cout << "6. read_only(a) = " << read_only(a) << '\n';

    std::vector<Vehicle> fleet;  // like ArrayList<Vehicle>, but it stores the cars themselves
    fleet.push_back(a);          // copies a into the vector
    fleet[0].accelerate(5.0);
    std::cout << "7. fleet[0]=" << fleet[0].speed_kph() << " a=" << a.speed_kph() << '\n';
    std::cout << "8. sizeof(Vehicle) = " << sizeof(Vehicle) << " bytes, all in one block\n";
    return 0;
}
