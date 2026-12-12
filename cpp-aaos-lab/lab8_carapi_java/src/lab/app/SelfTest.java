package lab.app;

import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

import lab.car.Car;
import lab.car.VehicleGear;
import lab.car.VehiclePropertyIds;
import lab.car.hardware.CarPropertyConfig;
import lab.car.hardware.CarPropertyValue;
import lab.car.hardware.property.CarPropertyManager;
import lab.car.hardware.property.CarPropertyManager.CarPropertyEventCallback;
import lab.car.hardware.property.PropertyAccessDeniedSecurityException;
import lab.car.internal.Wire;

/**
 * Checks for the Java side, without JUnit so plain javac is enough.
 *   java -cp build/java lab.app.SelfTest           offline checks
 *   java -cp build/java lab.app.SelfTest --live    also talk to a running vhal_server
 */
public final class SelfTest {
    private static int failures;
    private static int checks;

    private SelfTest() {}

    private static void check(boolean ok, String what) {
        checks++;
        if (!ok) {
            failures++;
        }
        System.out.println((ok ? "ok   " : "FAIL ") + what);
    }

    public static void main(String[] args) throws Exception {
        // The ID is built from bit fields: SYSTEM | GLOBAL | FLOAT | 0x0207.
        check(VehiclePropertyIds.PERF_VEHICLE_SPEED == (0x10000000 | 0x01000000 | 0x00600000 | 0x0207),
                "PERF_VEHICLE_SPEED = SYSTEM | GLOBAL | FLOAT | 0x0207");
        check(VehiclePropertyIds.PERF_VEHICLE_SPEED == 291504647, "PERF_VEHICLE_SPEED = 291504647, Android's number");
        check(VehiclePropertyIds.GEAR_SELECTION == 289408000, "GEAR_SELECTION = 289408000");
        check((VehiclePropertyIds.GEAR_SELECTION & 0x00FF0000) == 0x00400000, "GEAR_SELECTION holds an INT32");
        check(VehicleGear.toString(VehicleGear.GEAR_DRIVE).equals("D") && VehicleGear.GEAR_PARK == 4, "VehicleGear numbers");
        check(Wire.parseId("0x21400110") == 0x21400110, "parse a vendor property ID");

        CarPropertyValue<?> v = Wire.parseValue("0x11600207 0 AVAILABLE 5000 FLOAT 22.2222");
        check(v.getPropertyId() == VehiclePropertyIds.PERF_VEHICLE_SPEED && v.getAreaId() == 0
                && v.getPropertyStatus() == CarPropertyValue.STATUS_AVAILABLE && v.getTimestamp() == 5000L
                && Math.abs((Float) v.getValue() - 22.2222f) < 1e-4f, "parse a speed value line");
        CarPropertyValue<?> u = Wire.parseValue("0x11600207 0 UNAVAILABLE 0 FLOAT");
        check(u.getPropertyStatus() == CarPropertyValue.STATUS_UNAVAILABLE, "parse an UNAVAILABLE value with no number");
        CarPropertyValue<?> s = Wire.parseValue("0x11100101 0 AVAILABLE 0 STRING virtual-ecu (learning car)");
        check("virtual-ecu (learning car)".equals(s.getValue()), "a STRING value keeps its spaces");
        CarPropertyConfig<?> c = Wire.parseConfig("CONFIG 0x11600207 PERF_VEHICLE_SPEED READ CONTINUOUS 1.0 100.0 FLOAT");
        check(c.getAccess() == CarPropertyConfig.VEHICLE_PROPERTY_ACCESS_READ
                && c.getChangeMode() == CarPropertyConfig.VEHICLE_PROPERTY_CHANGE_MODE_CONTINUOUS
                && c.getMaxSampleRate() == 100f && c.getPropertyType() == Float.class && c.isGlobalProperty(),
                "parse a config line");

        if (args.length > 0 && args[0].equals("--live")) {
            live(args.length > 1 ? Integer.parseInt(args[1]) : Car.DEFAULT_PORT);
        }
        System.out.println("RESULT: " + (failures == 0 ? "PASS" : "FAIL") + " (" + (checks - failures) + "/" + checks + ")");
        System.exit(failures == 0 ? 0 : 1);
    }

    /** Talks to a running vhal_server (no car needed). */
    private static void live(int port) throws InterruptedException {
        try (Car car = Car.createCar("127.0.0.1", port)) {
            CarPropertyManager pm = car.getCarManager(CarPropertyManager.class);
            List<CarPropertyConfig<?>> list = pm.getPropertyList();
            check(list.size() == 8, "live: 8 properties listed");
            check("virtual-ecu (learning car)".equals(pm.getProperty(String.class, VehiclePropertyIds.INFO_MAKE, 0).getValue()),
                    "live: read INFO_MAKE");
            boolean denied = false;
            try {
                pm.setFloatProperty(VehiclePropertyIds.PERF_VEHICLE_SPEED, 0, 1f);
            } catch (PropertyAccessDeniedSecurityException e) {
                denied = true;
            }
            check(denied, "live: writing speed throws PropertyAccessDeniedSecurityException");
            boolean bad = false;
            try {
                pm.setIntProperty(SpeedometerApp.VENDOR_CRUISE_REQUEST, 0, 999);
            } catch (IllegalArgumentException e) {
                bad = true;
            }
            check(bad, "live: cruise request 999 km/h throws IllegalArgumentException");

            CountDownLatch first = new CountDownLatch(1);
            AtomicReference<String> thread = new AtomicReference<>();
            CarPropertyEventCallback cb = new CarPropertyEventCallback() {
                @Override
                public void onChangeEvent(CarPropertyValue<?> value) {
                    thread.set(Thread.currentThread().getName());
                    first.countDown();
                }

                @Override
                public void onErrorEvent(int propertyId, int areaId) {}
            };
            check(pm.subscribePropertyEvents(VehiclePropertyIds.GEAR_SELECTION, cb), "live: subscribe to GEAR_SELECTION");
            check(first.await(2, TimeUnit.SECONDS), "live: the current gear arrives at once (even before OK SUB)");
            check("vhal-events".equals(thread.get()), "live: callbacks run on the event thread, not main");
            check(!pm.subscribePropertyEvents(VehiclePropertyIds.INFO_MAKE, cb), "live: a STATIC property cannot be subscribed");
            pm.unsubscribePropertyEvents(cb);
        }
    }
}
