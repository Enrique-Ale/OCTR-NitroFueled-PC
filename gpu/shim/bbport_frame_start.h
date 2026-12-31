// SPDX-License-Identifier: GPL-2.0-or-later
// Low latency with a frame limit: when the game may start its next frame.
//
// The limit is kept where frames are shown: a finished frame waits in the queue for its slot. A PC that is
// faster than the limit fills that queue, the game only stops once it has no buffer left to draw in, and every
// frame is shown about three periods after it began (51 ms at 60 FPS, 22 at 144, 13.7 at 240, measured on a
// RTX 5080 that needs 2 ms a frame). NVIDIA Reflex and AMD Anti-Lag 2 see the GPU's queue, not this one.
//
// So the game's thread waits at the start of the frame instead: until the frame's slot, less the time frames
// take from their start until they are ready, less a margin. Below the limit there is nothing to wait for.
#pragma once

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <mutex>

namespace BbLatency {

class FrameStart {
public:
    using Clock = std::chrono::steady_clock;
    using Time = Clock::time_point;
    using Span = std::chrono::nanoseconds;

    /// The game's thread: frame id begins now.
    void Started(std::uint64_t id, Time now) {
        std::scoped_lock lock{mutex};
        starts[id % starts.size()] = {id, now};
    }

    /// Frame id is drawn and goes to the queue.
    void Ready(std::uint64_t id, Time now) {
        std::scoped_lock lock{mutex};
        const auto& start = starts[id % starts.size()];
        if (start.id != id) {
            return;
        }
        // At once up to a slower frame, slowly down: a slow one is seldom alone.
        const Span work = now - start.at;
        lead = work > lead ? work : lead - (lead - work) / 64;
    }

    /// Frame id is shown now; the next one's slot is at next. A period of 0: no limit.
    void Shown(std::uint64_t id, Time now, Time next, Span frame_period) {
        std::scoped_lock lock{mutex};
        if (period != frame_period) {
            lead = 2 * frame_period; // unknown: the time a frame takes now has the wait for a buffer in it
        }
        shown = id;
        shown_at = now;
        next_slot = next;
        period = frame_period;
        const auto& start = starts[id % starts.size()];
        if (start.id == id) {
            total += now - start.at;
            ++count;
        }
    }

    /// When frame id should begin; now or earlier: at once.
    Time Begin(std::uint64_t id, Time now) {
        std::scoped_lock lock{mutex};
        if (period.count() <= 0 || id <= shown || id - shown > 8 || now - shown_at > 4 * period) {
            return now; // no limit, or nothing shown lately (loading, a minimised window)
        }
        lead = std::min(lead, 2 * period);
        const Span margin = std::clamp<Span>(period / 8, std::chrono::microseconds(500), std::chrono::microseconds(1500));
        const Time slot = next_slot + std::int64_t(id - shown - 1) * period;
        return std::min(slot - lead - margin, now + 2 * period);
    }

    /// The mean time from a frame's start until it was shown since the last call (ms), 0 without frames.
    double TakeMeanMs() {
        std::scoped_lock lock{mutex};
        const double ms = count ? std::chrono::duration<double, std::milli>(total).count() / count : 0.0;
        total = {};
        count = 0;
        return ms;
    }

private:
    struct Start {
        std::uint64_t id = 0;
        Time at{};
    };
    std::mutex mutex;
    std::array<Start, 16> starts{};
    std::uint64_t shown = 0;
    Time shown_at{}, next_slot{};
    Span period{}, lead{}, total{};
    std::uint32_t count = 0;
};

} // namespace BbLatency
