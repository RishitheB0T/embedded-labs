package lab.app;

import java.util.concurrent.atomic.AtomicInteger;

import lab.car.Car;
import lab.car.VehicleGear;
import lab.car.VehicleIgnitionState;
import lab.car.VehiclePropertyIds;
import lab.car.hardware.CarPropertyConfig;
import lab.car.hardware.CarPropertyValue;
import lab.car.hardware.property.CarPropertyManager;
import lab.car.hardware.property.CarPropertyManager.CarPropertyEventCallback;
import lab.car.hardware.property.PropertyAccessDeniedSecurityException;

/**
 * A console "speedometer app" written exactly the way an Android Automotive app
 * uses the Car API: connect, get the property manager, subscribe, react to events.
 *
 * <pre>
 *   java -cp build/java lab.app.SpeedometerApp [--cruise 80] [--seconds 10] [--port 47110]
 * </pre>
 * Move these lines into an Android Activity (lab 9) and only the imports change.
 */
public final class SpeedometerApp {
    // Our learning car's own (vendor) properties: same numbers as lab 7's types.hpp.
    static final int VENDOR_CRUISE_STATE = 0x21400101;
    static final int VENDOR_CRUISE_SET_SPEED = 0x21600102;
    static final int VENDOR_CRUISE_REQUEST = 0x21400110;

    private SpeedometerApp() {}

    /** A name for any property: Android's own names, plus our vendor ones. */
    static String name(int propertyId) {
        switch (propertyId) {
            case VENDOR_CRUISE_STATE: return "VENDOR_CRUISE_STATE";
            case VENDOR_CRUISE_SET_SPEED: return "VENDOR_CRUISE_SET_SPEED";
            case VENDOR_CRUISE_REQUEST: return "VENDOR_CRUISE_REQUEST";
            default: return VehiclePropertyIds.toString(propertyId);
        }
    }

    /**
     * What the screen shows. The event thread writes these fields and the main
     * thread reads them, so they are volatile: every read sees the newest write.
     */
    static final class Dashboard implements CarPropertyEventCallback {
        volatile float speedMps;
        volatile boolean speedAvailable;
        volatile int gear = VehicleGear.GEAR_UNKNOWN;
        volatile int ignition = VehicleIgnitionState.UNDEFINED;
        volatile int cruiseState = -1;
        volatile float cruiseSetMps;
        volatile String callbackThread = "";
        final AtomicInteger speedEvents = new AtomicInteger();

        @Override
        public void onChangeEvent(CarPropertyValue<?> v) {
            callbackThread = Thread.currentThread().getName();
            boolean ok = v.getPropertyStatus() == CarPropertyValue.STATUS_AVAILABLE;
            switch (v.getPropertyId()) {
                case VehiclePropertyIds.PERF_VEHICLE_SPEED:
                    speedEvents.incrementAndGet();
                    speedAvailable = ok;
                    if (ok) {
                        speedMps = (Float) v.getValue();
                    }
                    break;
                case VehiclePropertyIds.GEAR_SELECTION:
                    if (ok) {
                        gear = (Integer) v.getValue();
                    }
                    break;
                case VehiclePropertyIds.IGNITION_STATE:
                    if (ok) {
                        ignition = (Integer) v.getValue();
                    }
                    break;
                case VENDOR_CRUISE_STATE:
                    if (ok) {
                        cruiseState = (Integer) v.getValue();
                    }
                    break;
                case VENDOR_CRUISE_SET_SPEED:
                    if (ok) {
                        cruiseSetMps = (Float) v.getValue();
                    }
                    break;
                default:
                    break;
            }
        }

        @Override
        public void onErrorEvent(int propertyId, int areaId) {
            System.out.println("[app] error event for " + name(propertyId));
        }

        String cruiseName() {
            switch (cruiseState) {
                case 0: return "OFF";
                case 1: return "ACTIVE";
                case 2: return "FAULT";
                default: return "?";
            }
        }

        String line() {
            String speed = speedAvailable ? String.format("%6.2f km/h", speedMps * 3.6f) : "  --.-- km/h (unavailable)";
            return String.format("speed %s | gear %s | ignition %s | cruise %s, set %.0f km/h | speed events %d",
                    speed, VehicleGear.toString(gear), VehicleIgnitionState.toString(ignition), cruiseName(),
                    cruiseSetMps * 3.6f, speedEvents.get());
        }
    }

    public static void main(String[] args) throws InterruptedException {
        String host = "127.0.0.1";
        int port = Car.DEFAULT_PORT;
        double seconds = 10;
        Integer cruise = null;
        for (int i = 0; i < args.length - 1; i++) {
            switch (args[i]) {
                case "--host": host = args[++i]; break;
                case "--port": port = Integer.parseInt(args[++i]); break;
                case "--seconds": seconds = Double.parseDouble(args[++i]); break;
                case "--cruise": cruise = Integer.parseInt(args[++i]); break;
                default: break;
            }
        }

        // 1. Connect and get the manager (Android: Car.createCar(context)).
        Car car = Car.createCar(host, port);
        CarPropertyManager pm = (CarPropertyManager) car.getCarManager(Car.PROPERTY_SERVICE);
        CarPropertyValue<String> make = pm.getProperty(String.class, VehiclePropertyIds.INFO_MAKE, 0);
        System.out.println("[app] connected to the car: " + make.getValue());
        for (CarPropertyConfig<?> c : pm.getPropertyList()) {
            String mode = c.getChangeMode() == CarPropertyConfig.VEHICLE_PROPERTY_CHANGE_MODE_CONTINUOUS ? "CONTINUOUS"
                    : c.getChangeMode() == CarPropertyConfig.VEHICLE_PROPERTY_CHANGE_MODE_ONCHANGE ? "ON_CHANGE" : "STATIC";
            System.out.printf("[app]   0x%08X  %-23s %-10s %s%n", c.getPropertyId(), name(c.getPropertyId()), mode,
                    c.getPropertyType().getSimpleName());
        }

        // 2. Subscribe. Speed changes all the time: ask for 5 updates a second (SENSOR_RATE_UI).
        //    Gear and cruise state change rarely: ON_CHANGE, no rate needed.
        Dashboard dash = new Dashboard();
        pm.subscribePropertyEvents(VehiclePropertyIds.PERF_VEHICLE_SPEED, CarPropertyManager.SENSOR_RATE_UI, dash);
        pm.subscribePropertyEvents(VehiclePropertyIds.GEAR_SELECTION, dash);
        pm.subscribePropertyEvents(VehiclePropertyIds.IGNITION_STATE, dash);
        pm.subscribePropertyEvents(VENDOR_CRUISE_STATE, dash);
        pm.subscribePropertyEvents(VENDOR_CRUISE_SET_SPEED, dash);

        // 3. Apps may not write what the car measures.
        try {
            pm.setFloatProperty(VehiclePropertyIds.PERF_VEHICLE_SPEED, 0, 30f);
        } catch (PropertyAccessDeniedSecurityException e) {
            System.out.println("[app] writing PERF_VEHICLE_SPEED was refused, as it should be (" + e.getMessage() + ")");
        }

        // 4. But they may write what the car offers: our vendor cruise request.
        if (cruise != null) {
            pm.setIntProperty(VENDOR_CRUISE_REQUEST, 0, cruise);
            System.out.println("[app] asked the car for cruise control at " + cruise + " km/h");
        }

        long end = System.nanoTime() + (long) (seconds * 1e9);
        while (System.nanoTime() < end) {
            Thread.sleep(1000);
            System.out.println("[app] " + dash.line());
        }

        // 5. Clean up (Android: in onDestroy()).
        pm.unsubscribePropertyEvents(dash);
        car.disconnect();
        System.out.printf("SUMMARY speed_kph=%.2f gear=%s cruise=%s set_kph=%.1f speed_events=%d callback_thread=%s%n",
                dash.speedMps * 3.6f, VehicleGear.toString(dash.gear), dash.cruiseName(), dash.cruiseSetMps * 3.6f,
                dash.speedEvents.get(), dash.callbackThread);
    }
}
