// types.cpp - names for printing.
#include "minivhal/types.hpp"

namespace minivhal {

bool can_read(Access a) noexcept { return a == Access::Read || a == Access::ReadWrite; }
bool can_write(Access a) noexcept { return a == Access::Write || a == Access::ReadWrite; }

const char* to_string(Access a) noexcept {
    switch (a) {
        case Access::Read: return "READ";
        case Access::Write: return "WRITE";
        case Access::ReadWrite: return "READ_WRITE";
        case Access::None:
        default: return "NONE";
    }
}
const char* to_string(ChangeMode m) noexcept {
    switch (m) {
        case ChangeMode::Static: return "STATIC";
        case ChangeMode::OnChange: return "ON_CHANGE";
        case ChangeMode::Continuous: return "CONTINUOUS";
        default: return "?";
    }
}
const char* to_string(PropStatus s) noexcept {
    switch (s) {
        case PropStatus::Available: return "AVAILABLE";
        case PropStatus::Unavailable: return "UNAVAILABLE";
        case PropStatus::Error: return "ERROR";
        default: return "?";
    }
}
const char* to_string(StatusCode c) noexcept {
    switch (c) {
        case StatusCode::Ok: return "OK";
        case StatusCode::TryAgain: return "TRY_AGAIN";
        case StatusCode::InvalidArg: return "INVALID_ARG";
        case StatusCode::NotAvailable: return "NOT_AVAILABLE";
        case StatusCode::AccessDenied: return "ACCESS_DENIED";
        case StatusCode::InternalError:
        default: return "INTERNAL_ERROR";
    }
}
const char* to_string(ValueType t) noexcept {
    switch (t) {
        case ValueType::String: return "STRING";
        case ValueType::Boolean: return "BOOLEAN";
        case ValueType::Int32: return "INT32";
        case ValueType::Int32Vec: return "INT32_VEC";
        case ValueType::Int64: return "INT64";
        case ValueType::Int64Vec: return "INT64_VEC";
        case ValueType::Float: return "FLOAT";
        case ValueType::FloatVec: return "FLOAT_VEC";
        case ValueType::Bytes: return "BYTES";
        case ValueType::Mixed: return "MIXED";
        default: return "?";
    }
}

}  // namespace minivhal
