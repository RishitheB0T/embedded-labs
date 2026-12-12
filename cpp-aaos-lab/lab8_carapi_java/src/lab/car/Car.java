package lab.car;

import java.io.IOException;

import lab.car.hardware.property.CarPropertyManager;
import lab.car.internal.VhalConnection;

/**
 * The entry point, shaped like android.car.Car.
 *
 * <p>Real Android: {@code Car car = Car.createCar(context);} connects your app to
 * CarService (a system service), which talks to the VHAL. Here there is no
 * Android, so createCar takes the address of the lab 7 mini VHAL instead,
 * and a TCP socket plays the part of Binder (Android's way for one process to
 * call another).
 */
public final class Car implements AutoCloseable {
    public static final String PROPERTY_SERVICE = "property";
    /** Reading speed needs this permission in real Android; it is a "dangerous" one, asked at runtime. */
    public static final String PERMISSION_SPEED = "android.car.permission.CAR_SPEED";
    public static final int DEFAULT_PORT = 47110;

    private final VhalConnection connection;
    private final CarPropertyManager propertyManager;

    private Car(VhalConnection connection) {
        this.connection = connection;
        this.propertyManager = new CarPropertyManager(connection);
        connection.start(propertyManager::onEventLine);
    }

    /** Connects to the mini VHAL. Throws IllegalStateException if it is not running. */
    public static Car createCar(String host, int port) {
        try {
            return new Car(VhalConnection.open(host, port));
        } catch (IOException e) {
            throw new IllegalStateException("cannot reach the mini VHAL at " + host + ":" + port
                    + " (is vhal_server running?)", e);
        }
    }

    public static Car createCar() {
        return createCar("127.0.0.1", DEFAULT_PORT);
    }

    /** Like the real one: ask by name, then cast. */
    public Object getCarManager(String serviceName) {
        return PROPERTY_SERVICE.equals(serviceName) ? propertyManager : null;
    }

    /** The typed version: no cast needed. */
    public <T> T getCarManager(Class<T> serviceClass) {
        return serviceClass == CarPropertyManager.class ? serviceClass.cast(propertyManager) : null;
    }

    public boolean isConnected() {
        return connection.isOpen();
    }

    /** Real apps call this in onDestroy(). Closing the socket also ends every subscription. */
    public void disconnect() {
        connection.close();
    }

    @Override
    public void close() {
        disconnect();
    }
}
