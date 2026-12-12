package lab.car.internal;

import lab.car.hardware.CarPropertyConfig;
import lab.car.hardware.CarPropertyValue;

/**
 * Turns the mini VHAL's text lines into Java objects (and is unit-tested by SelfTest).
 * In real Android this job is done by Binder and Parcels, never by hand.
 *
 * <pre>
 *   value line:  0x11600207 0 AVAILABLE 123456789 FLOAT 22.2222
 *                prop       area status timestamp_ns type values...
 *   config line: CONFIG 0x11600207 PERF_VEHICLE_SPEED READ CONTINUOUS 1.0 100.0 FLOAT
 * </pre>
 */
public final class Wire {
    private Wire() {}

    public static int parseId(String hex) {
        String digits = hex.startsWith("0x") || hex.startsWith("0X") ? hex.substring(2) : hex;
        return Integer.parseUnsignedInt(digits, 16);
    }

    public static String hex(int propertyId) {
        return String.format("0x%08X", propertyId);
    }

    public static CarPropertyValue<?> parseValue(String line) {
        String[] p = line.split(" ", 6);
        int prop = parseId(p[0]);
        int area = Integer.parseInt(p[1]);
        int status = statusOf(p[2]);
        long timestamp = Long.parseLong(p[3]);
        String type = p[4];
        String rest = p.length > 5 ? p[5].trim() : "";
        switch (type) {
            case "FLOAT":
                return new CarPropertyValue<>(prop, area, status, timestamp, rest.isEmpty() ? 0.0f : Float.parseFloat(rest));
            case "INT32":
                return new CarPropertyValue<>(prop, area, status, timestamp, rest.isEmpty() ? 0 : Integer.parseInt(rest));
            case "BOOLEAN":
                return new CarPropertyValue<>(prop, area, status, timestamp, "1".equals(rest));
            default:
                return new CarPropertyValue<>(prop, area, status, timestamp, rest);
        }
    }

    public static CarPropertyConfig<?> parseConfig(String line) {
        String[] p = line.split(" ");  // CONFIG id name access mode min max type
        int prop = parseId(p[1]);
        int access;
        switch (p[3]) {
            case "READ": access = CarPropertyConfig.VEHICLE_PROPERTY_ACCESS_READ; break;
            case "WRITE": access = CarPropertyConfig.VEHICLE_PROPERTY_ACCESS_WRITE; break;
            case "READ_WRITE": access = CarPropertyConfig.VEHICLE_PROPERTY_ACCESS_READ_WRITE; break;
            default: access = CarPropertyConfig.VEHICLE_PROPERTY_ACCESS_NONE;
        }
        int mode;
        switch (p[4]) {
            case "ON_CHANGE": mode = CarPropertyConfig.VEHICLE_PROPERTY_CHANGE_MODE_ONCHANGE; break;
            case "CONTINUOUS": mode = CarPropertyConfig.VEHICLE_PROPERTY_CHANGE_MODE_CONTINUOUS; break;
            default: mode = CarPropertyConfig.VEHICLE_PROPERTY_CHANGE_MODE_STATIC;
        }
        float min = Float.parseFloat(p[5]);
        float max = Float.parseFloat(p[6]);
        switch (p[7]) {
            case "FLOAT": return new CarPropertyConfig<>(prop, access, mode, min, max, Float.class);
            case "INT32": return new CarPropertyConfig<>(prop, access, mode, min, max, Integer.class);
            case "BOOLEAN": return new CarPropertyConfig<>(prop, access, mode, min, max, Boolean.class);
            default: return new CarPropertyConfig<>(prop, access, mode, min, max, String.class);
        }
    }

    private static int statusOf(String s) {
        switch (s) {
            case "AVAILABLE": return CarPropertyValue.STATUS_AVAILABLE;
            case "UNAVAILABLE": return CarPropertyValue.STATUS_UNAVAILABLE;
            default: return CarPropertyValue.STATUS_ERROR;
        }
    }
}
