package lab.car.hardware;

/** What a property is and how it may be used, shaped like android.car.hardware.CarPropertyConfig. */
public final class CarPropertyConfig<T> {
    public static final int VEHICLE_PROPERTY_ACCESS_NONE = 0;
    public static final int VEHICLE_PROPERTY_ACCESS_READ = 1;
    public static final int VEHICLE_PROPERTY_ACCESS_WRITE = 2;
    public static final int VEHICLE_PROPERTY_ACCESS_READ_WRITE = 3;
    public static final int VEHICLE_PROPERTY_CHANGE_MODE_STATIC = 0;
    public static final int VEHICLE_PROPERTY_CHANGE_MODE_ONCHANGE = 1;
    public static final int VEHICLE_PROPERTY_CHANGE_MODE_CONTINUOUS = 2;

    private final int propertyId;
    private final int access;
    private final int changeMode;
    private final float minSampleRate;
    private final float maxSampleRate;
    private final Class<T> type;

    public CarPropertyConfig(int propertyId, int access, int changeMode, float minSampleRate, float maxSampleRate,
                             Class<T> type) {
        this.propertyId = propertyId;
        this.access = access;
        this.changeMode = changeMode;
        this.minSampleRate = minSampleRate;
        this.maxSampleRate = maxSampleRate;
        this.type = type;
    }

    public int getPropertyId() { return propertyId; }
    public int getAccess() { return access; }
    public int getChangeMode() { return changeMode; }
    public float getMinSampleRate() { return minSampleRate; }
    public float getMaxSampleRate() { return maxSampleRate; }
    public Class<T> getPropertyType() { return type; }
    public boolean isGlobalProperty() { return (propertyId & 0x0F000000) == 0x01000000; }
}
