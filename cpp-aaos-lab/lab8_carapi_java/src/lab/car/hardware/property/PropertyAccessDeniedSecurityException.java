package lab.car.hardware.property;

/** Same name as Android's: the car refused, for example a write to a read-only property. */
public class PropertyAccessDeniedSecurityException extends SecurityException {
    private static final long serialVersionUID = 1L;

    public PropertyAccessDeniedSecurityException(String message) {
        super(message);
    }
}
