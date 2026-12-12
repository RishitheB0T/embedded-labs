package lab.car.hardware.property;

/** Same name as Android's: the property exists, but has no usable value right now. */
public class PropertyNotAvailableException extends IllegalStateException {
    private static final long serialVersionUID = 1L;

    public PropertyNotAvailableException(String message) {
        super(message);
    }
}
