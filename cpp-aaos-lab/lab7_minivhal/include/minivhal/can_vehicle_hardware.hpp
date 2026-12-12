// can_vehicle_hardware.hpp - turns virtual-ecu CAN frames into VHAL properties.
//
//   CAN 0x100 VEHICLE_SPEED  speed km/h  -> PERF_VEHICLE_SPEED  (m/s, float)
//   CAN 0x101 VEHICLE_ODO    metres      -> PERF_ODOMETER       (km, float)
//   CAN 0x320 BODY_STATUS    gear P/R/N/D -> GEAR_SELECTION     (VehicleGear bits)
//                            ignition    -> IGNITION_STATE     (ON / OFF)
//   CAN 0x210 CRUISE_STATUS  state, set  -> VENDOR_CRUISE_STATE, VENDOR_CRUISE_SET_SPEED
//   VENDOR_CRUISE_REQUEST written by an app -> CAN 0x300 DRIVER_CMD
//
// Notice the unit change: CAN carries km/h, Android wants metres per second.
#pragma once

#include <map>

#include "minivhal/vehicle_hardware.hpp"
#include "vecu/bus.hpp"

namespace minivhal {

class CanVehicleHardware final : public VehicleHardware {
public:
    static constexpr std::int64_t kSpeedTimeoutNs = 500'000'000;  // 0.5 s of silence = UNAVAILABLE

    explicit CanVehicleHardware(vecu::Bus& bus);

    std::vector<PropConfig> getAllPropertyConfigs() const override;
    std::optional<VehiclePropValue> getValue(std::int32_t prop, std::int32_t area) const override;
    StatusCode setValue(const VehiclePropValue& value) override;
    void registerOnPropertyChangeEvent(PropertyChangeCallback callback) override;
    void poll(std::int64_t now_ns) override;

private:
    // Stores a value; reports it if it is CONTINUOUS or if it changed.
    void update(std::int32_t prop, PropStatus status, RawPropValues value, std::int64_t now_ns,
                std::vector<VehiclePropValue>& events);
    [[nodiscard]] const PropConfig* find_config(std::int32_t prop) const;

    vecu::Bus& bus_;
    std::vector<PropConfig> configs_;
    std::map<std::int32_t, VehiclePropValue> values_;  // prop -> latest value
    PropertyChangeCallback on_change_;
    std::int64_t last_speed_ns_ = -1;
};

}  // namespace minivhal
