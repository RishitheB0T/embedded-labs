// lab1_classes/Vehicle.java - the same story in Java, for comparison.
// Run:  javac -d /tmp/lab1 Vehicle.java && java -cp /tmp/lab1 Vehicle
import java.util.ArrayList;
import java.util.List;

public class Vehicle {
    private final String name;
    private final double massKg;
    private double speedKph = 0.0;

    public Vehicle(String name, double massKg) {
        this.name = name;
        this.massKg = massKg;
    }

    public double speedKph() { return speedKph; }
    public void accelerate(double deltaKph) { speedKph += deltaKph; }

    // Java passes the REFERENCE by value: the method can change the object.
    static void byValue(Vehicle v) { v.accelerate(10.0); }

    private static String n(double d) { return d == Math.rint(d) ? String.valueOf((long) d) : String.valueOf(d); }

    public static void main(String[] args) {
        Vehicle a = new Vehicle("ego", 1500.0);  // always on the heap, freed by the garbage collector
        Vehicle b = a;                           // SAME object, second name
        b.accelerate(50.0);
        System.out.println("1. after b.accelerate(50): a=" + n(a.speedKph()) + " b=" + n(b.speedKph()));

        Vehicle r = a;
        r.accelerate(30.0);
        System.out.println("2. after r.accelerate(30): a=" + n(a.speedKph()));

        byValue(a);
        System.out.println("3. after byValue(a):      a=" + n(a.speedKph()));
        System.out.println("4. (Java has no pass-by-reference of a variable)");
        System.out.println("5. (Java has no pointers you can see)");
        System.out.println("6. a.speedKph() = " + n(a.speedKph()));

        List<Vehicle> fleet = new ArrayList<>();  // stores references, not cars
        fleet.add(a);
        fleet.get(0).accelerate(5.0);
        System.out.println("7. fleet.get(0)=" + n(fleet.get(0).speedKph()) + " a=" + n(a.speedKph()));
    }
}
