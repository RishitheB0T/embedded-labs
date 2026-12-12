package lab.car;

/** Gear values with the same numbers as android.car.VehicleGear: one bit per gear. */
public final class VehicleGear {
    private VehicleGear() {}

    public static final int GEAR_UNKNOWN = 0x0000;
    public static final int GEAR_NEUTRAL = 0x0001;
    public static final int GEAR_REVERSE = 0x0002;
    public static final int GEAR_PARK = 0x0004;
    public static final int GEAR_DRIVE = 0x0008;
    public static final int GEAR_FIRST = 0x0010;

    public static String toString(int gear) {
        switch (gear) {
            case GEAR_NEUTRAL: return "N";
            case GEAR_REVERSE: return "R";
            case GEAR_PARK: return "P";
            case GEAR_DRIVE: return "D";
            case GEAR_FIRST: return "1";
            default: return "?";
        }
    }
}
