#pragma once

#include <chrono>
#include <optional>
#include <string>

namespace nerf_launch_system {

// Only complete STATUS replies count. Boot messages and command echoes are not feedback.
class Feedback {
public:
    using Clock = std::chrono::steady_clock;
    using Time = Clock::time_point;

    void receive(const std::string &bytes, Time now) {
        for (char ch : bytes) {
            if (ch == '\r' || ch == '\n') {
                if (!discard_ && (line_ == "STATUS: ARMED" || line_ == "STATUS: DISARMED")) {
                    armed_ = line_ == "STATUS: ARMED";
                    stamp_ = now;
                }
                line_.clear();
                discard_ = false;
            } else if (line_.size() < 80) {
                line_ += ch;
            } else {
                discard_ = true;
            }
        }
    }

    std::optional<bool> state(Time now) const {
        if (!armed_.has_value() || now < stamp_ || now - stamp_ >= std::chrono::seconds(1)) {
            return std::nullopt;
        }
        return armed_;
    }

private:
    std::string line_;
    bool discard_ = false;
    Time stamp_{};
    std::optional<bool> armed_;
};

}  // namespace nerf_launch_system
