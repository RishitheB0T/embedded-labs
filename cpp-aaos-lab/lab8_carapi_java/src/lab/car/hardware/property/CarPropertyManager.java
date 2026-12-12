package lab.car.hardware.property;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import lab.car.hardware.CarPropertyConfig;
import lab.car.hardware.CarPropertyValue;
import lab.car.internal.VhalConnection;
import lab.car.internal.Wire;

/**
 * Read, write and subscribe to vehicle properties: shaped like
 * android.car.hardware.property.CarPropertyManager, with the same method names.
 *
 * <p>What is ours, not Android's: there is no permission check (Android checks
 * e.g. CAR_SPEED before you may read speed), and when several callbacks want
 * one property at different rates, all of them get the highest rate.
 */
public final class CarPropertyManager {
    public static final float SENSOR_RATE_ONCHANGE = 0f;
    public static final float SENSOR_RATE_NORMAL = 1f;
    public static final float SENSOR_RATE_UI = 5f;
    public static final float SENSOR_RATE_FAST = 10f;
    public static final float SENSOR_RATE_FASTEST = 100f;

    /** Same shape as Android's callback interface. Runs on the event thread, not yours. */
    public interface CarPropertyEventCallback {
        void onChangeEvent(CarPropertyValue<?> value);

        void onErrorEvent(int propertyId, int areaId);
    }

    private final VhalConnection vhal;
    private final Map<Integer, CarPropertyConfig<?>> configs = new ConcurrentHashMap<>();
    // property -> (callback -> rate it asked for)
    private final Map<Integer, Map<CarPropertyEventCallback, Float>> subscribers = new ConcurrentHashMap<>();

    /** Apps never call this: Car does (like Android, where Car hands out managers). */
    public CarPropertyManager(VhalConnection vhal) {
        this.vhal = vhal;
    }

    // ---- configs --------------------------------------------------------------

    public List<CarPropertyConfig<?>> getPropertyList() {
        loadConfigs();
        List<CarPropertyConfig<?>> list = new ArrayList<>(configs.values());
        list.sort((a, b) -> Integer.compareUnsigned(a.getPropertyId(), b.getPropertyId()));
        return Collections.unmodifiableList(list);
    }

    public CarPropertyConfig<?> getCarPropertyConfig(int propertyId) {
        loadConfigs();
        return configs.get(propertyId);
    }

    private void loadConfigs() {
        if (!configs.isEmpty()) {
            return;
        }
        for (String line : vhal.request("LIST")) {
            if (line.startsWith("CONFIG ")) {
                CarPropertyConfig<?> c = Wire.parseConfig(line);
                configs.put(c.getPropertyId(), c);
            }
        }
    }

    // ---- reading and writing --------------------------------------------------

    @SuppressWarnings("unchecked")
    public <E> CarPropertyValue<E> getProperty(int propertyId, int areaId) {
        String reply = vhal.request("GET " + Wire.hex(propertyId)).get(0);
        if (!reply.startsWith("VALUE ")) {
            throw toException(reply);
        }
        return (CarPropertyValue<E>) Wire.parseValue(reply.substring(6));
    }

    public <E> CarPropertyValue<E> getProperty(Class<E> clazz, int propertyId, int areaId) {
        CarPropertyValue<E> v = getProperty(propertyId, areaId);
        if (v.getValue() != null && !clazz.isInstance(v.getValue())) {
            throw new IllegalArgumentException(Wire.hex(propertyId) + " holds " + v.getValue().getClass().getSimpleName()
                    + ", not " + clazz.getSimpleName());
        }
        return v;
    }

    /** Throws PropertyNotAvailableException when the car has no usable value (like Android R and later). */
    public float getFloatProperty(int propertyId, int areaId) {
        CarPropertyValue<Float> v = getProperty(Float.class, propertyId, areaId);
        requireAvailable(v);
        return v.getValue();
    }

    public int getIntProperty(int propertyId, int areaId) {
        CarPropertyValue<Integer> v = getProperty(Integer.class, propertyId, areaId);
        requireAvailable(v);
        return v.getValue();
    }

    public boolean isPropertyAvailable(int propertyId, int areaId) {
        try {
            return getProperty(propertyId, areaId).getPropertyStatus() == CarPropertyValue.STATUS_AVAILABLE;
        } catch (RuntimeException e) {
            return false;
        }
    }

    public void setIntProperty(int propertyId, int areaId, int val) {
        String reply = vhal.request("SET " + Wire.hex(propertyId) + " " + val).get(0);
        if (!reply.startsWith("OK")) {
            throw toException(reply);
        }
    }

    public void setFloatProperty(int propertyId, int areaId, float val) {
        String reply = vhal.request("SET " + Wire.hex(propertyId) + " " + val).get(0);
        if (!reply.startsWith("OK")) {
            throw toException(reply);
        }
    }

    // ---- subscriptions --------------------------------------------------------

    /** ON_CHANGE properties: no rate needed. */
    public boolean subscribePropertyEvents(int propertyId, CarPropertyEventCallback callback) {
        return subscribePropertyEvents(propertyId, SENSOR_RATE_ONCHANGE, callback);
    }

    /** CONTINUOUS properties: give a rate, e.g. SENSOR_RATE_UI (5 times a second). */
    public boolean subscribePropertyEvents(int propertyId, float updateRateHz, CarPropertyEventCallback callback) {
        CarPropertyConfig<?> config = getCarPropertyConfig(propertyId);
        if (config == null) {
            return false;
        }
        Map<CarPropertyEventCallback, Float> forProp = subscribers.computeIfAbsent(propertyId, k -> new ConcurrentHashMap<>());
        // Register first: the VHAL sends the current value at once, even before it says "OK SUB".
        forProp.put(callback, updateRateHz);
        if (!sendSubscription(propertyId, config)) {
            forProp.remove(callback);
            if (forProp.isEmpty()) {
                subscribers.remove(propertyId);
            }
            return false;
        }
        return true;
    }

    /** Stops every subscription of this callback. */
    public void unsubscribePropertyEvents(CarPropertyEventCallback callback) {
        for (Integer propertyId : new ArrayList<>(subscribers.keySet())) {
            unsubscribePropertyEvents(propertyId, callback);
        }
    }

    public void unsubscribePropertyEvents(int propertyId, CarPropertyEventCallback callback) {
        Map<CarPropertyEventCallback, Float> forProp = subscribers.get(propertyId);
        if (forProp == null || forProp.remove(callback) == null) {
            return;
        }
        if (forProp.isEmpty()) {
            subscribers.remove(propertyId);
            if (vhal.isOpen()) {
                vhal.request("UNSUB " + Wire.hex(propertyId));
            }
        } else {
            sendSubscription(propertyId, getCarPropertyConfig(propertyId));  // maybe a lower rate now
        }
    }

    /** @deprecated Android's older name; use subscribePropertyEvents. */
    @Deprecated
    public boolean registerCallback(CarPropertyEventCallback callback, int propertyId, float updateRateHz) {
        return subscribePropertyEvents(propertyId, updateRateHz, callback);
    }

    /** @deprecated Android's older name; use unsubscribePropertyEvents. */
    @Deprecated
    public void unregisterCallback(CarPropertyEventCallback callback) {
        unsubscribePropertyEvents(callback);
    }

    private boolean sendSubscription(int propertyId, CarPropertyConfig<?> config) {
        Map<CarPropertyEventCallback, Float> forProp = subscribers.get(propertyId);
        float rate = 0f;
        if (config.getChangeMode() == CarPropertyConfig.VEHICLE_PROPERTY_CHANGE_MODE_CONTINUOUS && forProp != null) {
            for (float r : forProp.values()) {
                rate = Math.max(rate, r);
            }
            rate = Math.max(rate, config.getMinSampleRate());
        }
        String reply = vhal.request("SUB " + Wire.hex(propertyId) + " " + rate).get(0);
        return reply.startsWith("OK");
    }

    /** Called by the event thread for each EVENT line. */
    public void onEventLine(String line) {
        CarPropertyValue<?> v = Wire.parseValue(line);
        Map<CarPropertyEventCallback, Float> forProp = subscribers.get(v.getPropertyId());
        if (forProp == null) {
            return;
        }
        for (CarPropertyEventCallback cb : forProp.keySet()) {
            if (v.getPropertyStatus() == CarPropertyValue.STATUS_ERROR) {
                cb.onErrorEvent(v.getPropertyId(), v.getAreaId());
            } else {
                cb.onChangeEvent(v);
            }
        }
    }

    // ---- errors ---------------------------------------------------------------

    private static void requireAvailable(CarPropertyValue<?> v) {
        if (v.getPropertyStatus() != CarPropertyValue.STATUS_AVAILABLE) {
            throw new PropertyNotAvailableException(Wire.hex(v.getPropertyId()) + " is not available right now");
        }
    }

    /** Maps "ERROR 0x11600207 ACCESS_DENIED" to the exception Android would throw. */
    private static RuntimeException toException(String reply) {
        String[] p = reply.split(" ");
        String code = p.length > 2 ? p[2] : "?";
        String what = (p.length > 1 ? p[1] : "?") + ": " + code;
        switch (code) {
            case "ACCESS_DENIED": return new PropertyAccessDeniedSecurityException(what);
            case "NOT_AVAILABLE":
            case "TRY_AGAIN": return new PropertyNotAvailableException(what);
            case "INVALID_ARG": return new IllegalArgumentException(what);
            default: return new IllegalStateException(what);
        }
    }
}
