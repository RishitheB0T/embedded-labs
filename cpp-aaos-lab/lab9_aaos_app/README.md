# Lab 9: a real Android Automotive app in the emulator

**The one idea:** in a car running Android Automotive OS (AAOS), an app never
reads CAN frames. It asks Android for *properties* such as `PERF_VEHICLE_SPEED`,
and the Vehicle HAL (VHAL) fills them from the car's networks. Labs 7 and 8
built both halves yourself. This lab runs the real thing.

```
 emulator "Car data" controls ─┐
 (or vecu_to_aaos.py + adb) ───┴─> VHAL ─> CarService ─> CarPropertyManager ─> MainActivity
                                   (FakeVehicleHardware)   (system service)      (your Java code)
```

> **Honest status.** The files here were written carefully against the
> developer.android.com and source.android.com pages listed at the bottom, and
> `MainActivity.java` type-checks against stand-in stubs, but this app was **not**
> built or run on an emulator: the machine that made the lab has no hardware
> virtualisation (KVM) and cannot download the Android SDK. Expect to fix small
> things that Android Studio points out (for example, a theme name).

## What you need

* A PC with 16 GB RAM if you can (8 GB works, slowly), and virtualisation turned
  on in the BIOS (Intel VT-x or AMD-V). On Windows, Android Studio sets up its
  own hypervisor driver.
* Android Studio, current stable version (free).

## Step 1: get an Android Automotive system image

1. Android Studio > **Tools > SDK Manager** > tab **SDK Platforms**.
2. Tick **Show Package Details** (bottom right).
3. Under Android 14 (API 34), tick **Android Automotive with Google APIs**:
   the `x86_64` one on Intel/AMD PCs, `arm64` on Apple Silicon Macs. Apply.

Pick **Google APIs**, not **Google Play**, for two reasons. Google APIs images
are "userdebug" builds, where `adb root` (needed for the VHAL commands below)
works; Google Play images are production ("user") builds, where it does not.
And on Google Play images, distraction-optimized screens of apps that were not
installed from the Play Store are hidden while driving.

## Step 2: create the car (the virtual device)

1. **Tools > Device Manager** > **+** > **Create Virtual Device**.
2. Category **Automotive** > **Automotive (1408p landscape)** > Next.
3. Choose the image from step 1 > Finish, then press ▶ to start it.

You now have a car's centre screen in a window.

## Step 3: create the app

1. **File > New > New Project** > **Empty Views Activity** > Next.
2. Name `VecuSpeedo`, package `com.example.vecuspeedo`, Language **Java**,
   Minimum SDK **API 29**. Finish.
3. Copy this lab's files over the generated ones:
   * `app/src/main/java/com/example/vecuspeedo/MainActivity.java`
   * `app/src/main/res/layout/activity_main.xml`
   * `app/src/main/AndroidManifest.xml` (or copy only the lines marked NEW)
4. In `app/build.gradle.kts`, inside `android { }`, add the one line from
   `app/build.gradle.kts.snippet`: `useLibrary("android.car")`.
5. **Sync Now**, pick the automotive device, press **Run**.
6. The app asks to read the car's speed: **Allow**.

**Java bridge:** `useLibrary` is like adding a JAR that the phone already has:
the `android.car` classes live in the car's system image, so you compile
against them but do not ship them inside your app.

## Step 4: make the car move

* Emulator toolbar **⋮ (Extended controls)** > **Car data**: set the speed and
  the gear. The app's numbers change.
* Or the **Car sensor data** tab: sliders for speed and gear.

Set a speed above 0 in gear D: Android now counts the car as **driving**. Our
activity keeps showing, because its manifest says
`distractionOptimized="true"`. Remove that line, run again, and the screen is
blocked while driving. That is driver distraction protection in action.

## Step 5 (optional): talk to the VHAL directly

```bash
adb root
adb shell dumpsys android.hardware.automotive.vehicle.IVehicle/default --help
adb shell dumpsys android.hardware.automotive.vehicle.IVehicle/default --get PERF_VEHICLE_SPEED
adb shell dumpsys android.hardware.automotive.vehicle.IVehicle/default --set GEAR_SELECTION -i 8
```

`--get` takes a name or a hex ID (`--get 0x11600207`). Read `--help` for how
`--set` takes a float on your image. (Older HIDL-based images use
`lshal debug android.hardware.automotive.vehicle@2.0::IVehicle/default` instead.)

## Step 6 (optional): let the virtual-ecu car drive the emulator

On a Linux machine that runs both the vECU and the emulator:

```bash
# terminal 1: the vECU car with the C++ ECU of lab 4 (see scripts/run_vecu_cpp.sh)
# terminal 2:
adb root
python3 lab9_aaos_app/vecu_to_aaos.py --vecu ../virtual-ecu --dry-run   # first just look
python3 lab9_aaos_app/vecu_to_aaos.py --vecu ../virtual-ecu             # then for real
```

The script reads speed and gear from the vECU bus and pushes them into the
emulator's VHAL with the `--set` commands above, so the app shows the speed of
the car your C++ ECU is driving. The dry run was checked against the running
vECU (output in `results/lab9/bridge_dry_run.txt`); the adb part needs your
emulator.

## Compare with lab 8

| Step | Lab 8 (console, this repo) | Lab 9 (Android) |
|---|---|---|
| connect | `Car.createCar("127.0.0.1", 47110)` | `Car.createCar(this)` |
| manager | `car.getCarManager(Car.PROPERTY_SERVICE)` | the same |
| subscribe | `subscribePropertyEvents(id, rate, cb)` | `registerCallback(cb, id, rate)` (older name, works everywhere) |
| permission | none | `CAR_SPEED`, asked at runtime |
| callback thread | `vhal-events` thread | main thread |
| clean up | `unsubscribePropertyEvents` + `disconnect` | the same, in `onDestroy()` |

## Sources

* Emulator for AAOS: developer.android.com/training/cars/testing/emulator
* Car, CarPropertyManager, CarPropertyValue, VehiclePropertyIds, VehicleGear:
  developer.android.com/reference/android/car/...
* VHAL debugging (`dumpsys --get/--set`): source.android.com/docs/automotive/vhal/vhal_debug
* Driver distraction guidelines: source.android.com/docs/automotive/driver_distraction/guidelines
