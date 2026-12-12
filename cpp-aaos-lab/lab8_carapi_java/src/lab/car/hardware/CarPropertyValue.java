package lab.car.hardware;

/**
 * One value of one property, shaped like android.car.hardware.CarPropertyValue.
 *
 * <p>Always check {@link #getPropertyStatus()} before {@link #getValue()}: when
 * the status is not AVAILABLE, the value means nothing (the Android docs say the same).
 */
public final class CarPropertyValue<T> {
    public static final int STATUS_AVAILABLE = 0;
    public static final int STATUS_UNAVAILABLE = 1;
    public static final int STATUS_ERROR = 2;

    private final int propertyId;
    private final int areaId;
    private final int status;
    private final long timestampNanos;
    private final T value;

    public CarPropertyValue(int propertyId, int areaId, int status, long timestampNanos, T value) {
        this.propertyId = propertyId;
        this.areaId = areaId;
        this.status = status;
        this.timestampNanos = timestampNanos;
        this.value = value;
    }

    public int getPropertyId() { return propertyId; }

    /** 0 for GLOBAL properties (one value for the whole car). */
    public int getAreaId() { return areaId; }

    public int getPropertyStatus() { return status; }

    /** @deprecated Android replaced this with {@link #getPropertyStatus()}. */
    @Deprecated
    public int getStatus() { return status; }

    /** When the value was measured, in nanoseconds. */
    public long getTimestamp() { return timestampNanos; }

    public T getValue() { return value; }

    @Override
    public String toString() {
        String s = status == STATUS_AVAILABLE ? "AVAILABLE" : status == STATUS_UNAVAILABLE ? "UNAVAILABLE" : "ERROR";
        return String.format("CarPropertyValue{0x%08X area=%d %s value=%s}", propertyId, areaId, s, value);
    }
}
