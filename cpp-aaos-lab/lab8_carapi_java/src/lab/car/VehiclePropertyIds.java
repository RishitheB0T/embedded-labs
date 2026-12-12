package lab.car;

/**
 * Property IDs, with the SAME numbers as Android's android.car.VehiclePropertyIds.
 *
 * <p>An ID is not just a number: its bits say what kind of value it is.
 * <pre>
 *   PERF_VEHICLE_SPEED = 0x11600207 = 291504647
 *     0x10000000  SYSTEM   (a standard property, not a carmaker's own)
 *     0x01000000  GLOBAL   (one value for the whole car, not per seat or door)
 *     0x00600000  FLOAT    (the value is a float)
 *     0x0207      its unique number
 * </pre>
 * The C++ VHAL of lab 7 builds the same numbers and checks them with static_assert.
 */
public final class VehiclePropertyIds {
    private VehiclePropertyIds() {}

    public static final int INFO_MAKE = 0x11100101;          // 286261505, STRING, STATIC
    public static final int PERF_ODOMETER = 0x11600204;      // 291504644, FLOAT km, CONTINUOUS
    public static final int PERF_VEHICLE_SPEED = 0x11600207; // 291504647, FLOAT m/s, CONTINUOUS
    public static final int GEAR_SELECTION = 0x11400400;     // 289408000, INT32 VehicleGear, ON_CHANGE
    public static final int CURRENT_GEAR = 0x11400401;       // 289408001 (the gear the gearbox is really in; not served by our mini VHAL)
    public static final int IGNITION_STATE = 0x11400409;     // 289408009, INT32 VehicleIgnitionState, ON_CHANGE

    /** Like Android's VehiclePropertyIds.toString(int): a name, or the ID in hex. */
    public static String toString(int property) {
        switch (property) {
            case INFO_MAKE: return "INFO_MAKE";
            case PERF_ODOMETER: return "PERF_ODOMETER";
            case PERF_VEHICLE_SPEED: return "PERF_VEHICLE_SPEED";
            case GEAR_SELECTION: return "GEAR_SELECTION";
            case CURRENT_GEAR: return "CURRENT_GEAR";
            case IGNITION_STATE: return "IGNITION_STATE";
            default: return String.format("0x%08X", property);
        }
    }
}
