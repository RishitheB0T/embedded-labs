// can_vehicle_hardware.cpp - the carmaker's half of our mini VHAL.
#include "minivhal/can_vehicle_hardware.hpp"

#include <chrono>
#include <utility>

#include "vecu/messages.hpp"

namespace minivhal {
namespace {

RawPropValues floats(float v) {
    RawPropValues r;
    r.float_values.push_back(v);
    return r;
}
RawPropValues ints(std::int32_t v) {
    RawPropValues r;
    r.int32_values.push_back(v);
    return r;
}

// virtual-ecu numbers its gears P=0, R=1, N=2, D=3; Android uses one bit per gear.
std::int32_t to_vehicle_gear(std::uint8_t vecu_gear) noexcept {
    switch (vecu_gear) {
        case 0U: return gear::kPark;
        case 1U: return gear::kReverse;
        case 2U: return gear::kNeutral;
        case 3U: return gear::kDrive;
        default: return gear::kUnknown;
    }
}

}  // namespace

CanVehicleHardware::CanVehicleHardware(vecu::Bus& bus) : bus_(bus) {
    configs_ = {
        {prop::INFO_MAKE, Access::Read, ChangeMode::Static, 0.0F, 0.0F, "INFO_MAKE"},
        {prop::PERF_VEHICLE_SPEED, Access::Read, ChangeMode::Continuous, 1.0F, 100.0F, "PERF_VEHICLE_SPEED"},
        {prop::PERF_ODOMETER, Access::Read, ChangeMode::Continuous, 1.0F, 10.0F, "PERF_ODOMETER"},
        {prop::GEAR_SELECTION, Access::Read, ChangeMode::OnChange, 0.0F, 0.0F, "GEAR_SELECTION"},
        {prop::IGNITION_STATE, Access::Read, ChangeMode::OnChange, 0.0F, 0.0F, "IGNITION_STATE"},
        {prop::VENDOR_CRUISE_STATE, Access::Read, ChangeMode::OnChange, 0.0F, 0.0F, "VENDOR_CRUISE_STATE"},
        {prop::VENDOR_CRUISE_SET_SPEED, Access::Read, ChangeMode::OnChange, 0.0F, 0.0F, "VENDOR_CRUISE_SET_SPEED"},
        {prop::VENDOR_CRUISE_REQUEST, Access::ReadWrite, ChangeMode::OnChange, 0.0F, 0.0F, "VENDOR_CRUISE_REQUEST"},
    };
    // Until the first frame arrives, the bus-fed values are UNAVAILABLE.
    for (const PropConfig& c : configs_) {
        VehiclePropValue v;
        v.prop = c.prop;
        v.status = PropStatus::Unavailable;
        values_[c.prop] = v;
    }
    RawPropValues make;
    make.string_value = "virtual-ecu (learning car)";
    values_[prop::INFO_MAKE] = VehiclePropValue{0, 0, prop::INFO_MAKE, PropStatus::Available, make};
    values_[prop::VENDOR_CRUISE_REQUEST] = VehiclePropValue{0, 0, prop::VENDOR_CRUISE_REQUEST, PropStatus::Available, ints(0)};
}

std::vector<PropConfig> CanVehicleHardware::getAllPropertyConfigs() const { return configs_; }

const PropConfig* CanVehicleHardware::find_config(std::int32_t p) const {
    for (const PropConfig& c : configs_) {
        if (c.prop == p) {
            return &c;
        }
    }
    return nullptr;
}

std::optional<VehiclePropValue> CanVehicleHardware::getValue(std::int32_t p, std::int32_t /*area*/) const {
    const auto it = values_.find(p);
    if (it == values_.end()) {
        return std::nullopt;
    }
    return it->second;
}

void CanVehicleHardware::registerOnPropertyChangeEvent(PropertyChangeCallback callback) { on_change_ = std::move(callback); }

void CanVehicleHardware::update(std::int32_t p, PropStatus status, RawPropValues value, std::int64_t now_ns,
                                std::vector<VehiclePropValue>& events) {
    VehiclePropValue& slot = values_[p];
    const PropConfig* cfg = find_config(p);
    const bool continuous = cfg != nullptr && cfg->change_mode == ChangeMode::Continuous;
    const bool changed = slot.status != status || !(slot.value == value);
    slot.prop = p;
    slot.status = status;
    slot.value = std::move(value);
    slot.timestamp_ns = now_ns;
    if (continuous || changed) {  // ON_CHANGE properties report only real changes
        events.push_back(slot);
    }
}

void CanVehicleHardware::poll(std::int64_t now_ns) {
    std::vector<VehiclePropValue> events;
    while (const auto f = bus_.receive(std::chrono::milliseconds{0})) {
        if (const auto s = vecu::VehicleSpeed::decode(*f)) {
            update(prop::PERF_VEHICLE_SPEED, PropStatus::Available, floats(static_cast<float>(s->speed_kph / 3.6)),
                   now_ns, events);
            last_speed_ns_ = now_ns;
        } else if (const auto o = vecu::VehicleOdo::decode(*f)) {
            update(prop::PERF_ODOMETER, PropStatus::Available, floats(static_cast<float>(o->distance_m / 1000.0)), now_ns,
                   events);
        } else if (const auto b = vecu::BodyStatus::decode(*f)) {
            update(prop::GEAR_SELECTION, PropStatus::Available, ints(to_vehicle_gear(b->gear)), now_ns, events);
            update(prop::IGNITION_STATE, PropStatus::Available, ints(b->ignition_on ? ignition::kOn : ignition::kOff),
                   now_ns, events);
        } else if (const auto c = vecu::CruiseStatus::decode(*f)) {
            update(prop::VENDOR_CRUISE_STATE, PropStatus::Available, ints(c->state), now_ns, events);
            update(prop::VENDOR_CRUISE_SET_SPEED, PropStatus::Available,
                   floats(static_cast<float>(c->set_speed_kph / 3.6)), now_ns, events);
        } else {
            // a frame we do not map to a property
        }
    }
    // Silence on the speed message: tell Android the value is no longer trustworthy.
    if (last_speed_ns_ >= 0 && now_ns - last_speed_ns_ > kSpeedTimeoutNs &&
        values_[prop::PERF_VEHICLE_SPEED].status == PropStatus::Available) {
        update(prop::PERF_VEHICLE_SPEED, PropStatus::Unavailable, values_[prop::PERF_VEHICLE_SPEED].value, now_ns, events);
    }
    if (!events.empty() && on_change_) {
        on_change_(events);
    }
}

StatusCode CanVehicleHardware::setValue(const VehiclePropValue& value) {
    if (value.prop != prop::VENDOR_CRUISE_REQUEST) {
        return StatusCode::AccessDenied;
    }
    if (value.value.int32_values.size() != 1U) {
        return StatusCode::InvalidArg;
    }
    const std::int32_t kph = value.value.int32_values[0];
    if (kph < 0 || kph > 250) {
        return StatusCode::InvalidArg;
    }
    vecu::DriverCmd cmd;  // the app's wish becomes a CAN frame for the cruise ECU
    cmd.cruise_on = kph > 0;
    cmd.set_speed_kph = static_cast<double>(kph);
    if (!bus_.send(cmd.encode())) {
        return StatusCode::TryAgain;
    }
    std::vector<VehiclePropValue> events;
    update(prop::VENDOR_CRUISE_REQUEST, PropStatus::Available, ints(kph), value.timestamp_ns, events);
    if (!events.empty() && on_change_) {
        on_change_(events);
    }
    return StatusCode::Ok;
}

}  // namespace minivhal
