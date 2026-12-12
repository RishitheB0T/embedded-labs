package lab.car;

/** Ignition values with the same numbers as the VHAL's VehicleIgnitionState enum. */
public final class VehicleIgnitionState {
    private VehicleIgnitionState() {}

    public static final int UNDEFINED = 0;
    public static final int LOCK = 1;
    public static final int OFF = 2;
    public static final int ACC = 3;
    public static final int ON = 4;
    public static final int START = 5;

    public static String toString(int state) {
        switch (state) {
            case LOCK: return "LOCK";
            case OFF: return "OFF";
            case ACC: return "ACC";
            case ON: return "ON";
            case START: return "START";
            default: return "UNDEFINED";
        }
    }
}
