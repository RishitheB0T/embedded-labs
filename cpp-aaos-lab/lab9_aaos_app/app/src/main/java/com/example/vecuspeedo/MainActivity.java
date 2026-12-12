package com.example.vecuspeedo;

import android.car.Car;
import android.car.VehicleGear;
import android.car.VehiclePropertyIds;
import android.car.hardware.CarPropertyValue;
import android.car.hardware.property.CarPropertyManager;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;

import java.util.Locale;

/**
 * A speedometer for Android Automotive OS. Compare it with lab 8's SpeedometerApp:
 * the Car API calls are the same, only the screen and the permission request are new.
 *
 * Data path in the emulator:
 *   emulator "Car data" controls -> VHAL (FakeVehicleHardware) -> CarService
 *   -> CarPropertyManager -> the callback below -> the TextViews.
 */
public class MainActivity extends AppCompatActivity {
    private Car car;
    private CarPropertyManager propertyManager;
    private TextView speedText;
    private TextView gearText;
    private TextView statusText;

    // Called by CarService for every new value. With no Handler given to Car,
    // it runs on the main thread, so it may touch the TextViews directly.
    private final CarPropertyManager.CarPropertyEventCallback callback =
            new CarPropertyManager.CarPropertyEventCallback() {
                @Override
                @SuppressWarnings("rawtypes")  // Android's interface declares the raw type
                public void onChangeEvent(CarPropertyValue value) {
                    if (!isAvailable(value)) {
                        statusText.setText("value not available right now");
                        return;
                    }
                    if (value.getPropertyId() == VehiclePropertyIds.PERF_VEHICLE_SPEED) {
                        float metresPerSecond = (Float) value.getValue();   // Android speaks m/s
                        speedText.setText(String.format(Locale.US, "%.0f km/h", metresPerSecond * 3.6f));
                    } else if (value.getPropertyId() == VehiclePropertyIds.GEAR_SELECTION) {
                        gearText.setText("gear " + gearName((Integer) value.getValue()));
                    }
                    statusText.setText("live");
                }

                @Override
                public void onErrorEvent(int propertyId, int areaId) {
                    statusText.setText("error from the car for " + VehiclePropertyIds.toString(propertyId));
                }
            };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        speedText = findViewById(R.id.speed);
        gearText = findViewById(R.id.gear);
        statusText = findViewById(R.id.status);

        // 1. Connect to CarService (a system service that owns the connection to the VHAL).
        car = Car.createCar(this);
        if (car == null) {
            statusText.setText("no CarService: run this on an Android Automotive device or emulator");
            return;
        }
        propertyManager = (CarPropertyManager) car.getCarManager(Car.PROPERTY_SERVICE);

        // 2. Speed is a dangerous permission: ask the driver once, at runtime.
        if (checkSelfPermission(Car.PERMISSION_SPEED) == PackageManager.PERMISSION_GRANTED) {
            startListening();
        } else {
            askSpeedPermission.launch(Car.PERMISSION_SPEED);  // shows the "Allow?" dialog
        }
    }

    // The dialog's answer arrives here (AndroidX Activity Result API; Java lambda = a small callback object).
    private final ActivityResultLauncher<String> askSpeedPermission =
            registerForActivityResult(new ActivityResultContracts.RequestPermission(), granted -> {
                if (granted) {
                    startListening();
                } else {
                    statusText.setText("speed permission refused");
                }
            });

    // 3. Subscribe. Newer Android versions name this subscribePropertyEvents(propertyId, rate,
    //    callback); registerCallback still works everywhere, so this lab uses it.
    @SuppressWarnings("deprecation")
    private void startListening() {
        propertyManager.registerCallback(callback, VehiclePropertyIds.PERF_VEHICLE_SPEED,
                CarPropertyManager.SENSOR_RATE_UI);         // CONTINUOUS: 5 updates a second
        propertyManager.registerCallback(callback, VehiclePropertyIds.GEAR_SELECTION,
                CarPropertyManager.SENSOR_RATE_ONCHANGE);   // ON_CHANGE: only when it changes
    }

    // 4. Clean up, or CarService keeps sending events to an app that is gone.
    @SuppressWarnings("deprecation")
    @Override
    protected void onDestroy() {
        if (propertyManager != null) {
            propertyManager.unregisterCallback(callback);
        }
        if (car != null) {
            car.disconnect();
        }
        super.onDestroy();
    }

    // getStatus() is the long-standing name; newer Android adds getPropertyStatus().
    @SuppressWarnings("deprecation")
    private static boolean isAvailable(CarPropertyValue<?> value) {
        return value.getStatus() == CarPropertyValue.STATUS_AVAILABLE;
    }

    private static String gearName(int gear) {
        switch (gear) {
            case VehicleGear.GEAR_PARK: return "P";
            case VehicleGear.GEAR_REVERSE: return "R";
            case VehicleGear.GEAR_NEUTRAL: return "N";
            case VehicleGear.GEAR_DRIVE: return "D";
            default: return "?";
        }
    }
}
