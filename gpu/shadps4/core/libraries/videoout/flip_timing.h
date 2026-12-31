// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <chrono>
#include <thread>

namespace Libraries::VideoOut {
inline auto NextFlipDeadline(std::chrono::steady_clock::time_point previous,
                             std::chrono::steady_clock::time_point now,
                             std::chrono::nanoseconds period) {
    // On time or a little late (wake-up jitter, a vblank): the next slot of the same grid, so a limit
    // of 60 gives 60 frames a second, not 59 (each frame's lateness added to the next one's wait).
    // A whole slot or more missed (loading, a slow frame): those slots are dropped, no burst.
    const auto next = previous + period;
    return next > now ? next : now + period;
}

/// A flip slot is kept to well under a millisecond. Windows sleeps in steps of the timer resolution (1 ms at
/// best, SDL's request): the last stretch is waited out in a yield loop.
inline void SleepUntilPrecise(std::chrono::steady_clock::time_point deadline) {
#ifdef _WIN32
    constexpr auto margin = std::chrono::microseconds(1500);
    if (deadline - std::chrono::steady_clock::now() > margin) {
        std::this_thread::sleep_until(deadline - margin);
    }
    while (std::chrono::steady_clock::now() < deadline) {
        std::this_thread::yield();
    }
#else
    std::this_thread::sleep_until(deadline);
#endif
}
} // namespace Libraries::VideoOut
