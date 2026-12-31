// gpu/shim/bbport_frame_start.h with a simulated game: three buffers, a CPU part, a GPU part, a frame limit.
#include "../gpu/shim/bbport_frame_start.h"
#include "../gpu/shadps4/core/libraries/videoout/flip_timing.h"
#include <cstdio>
#include <cstdlib>
#include <vector>

using namespace std::chrono;
using FS = BbLatency::FrameStart;

struct Result { double latency_ms, fps, late; };

// One thread's order of events is enough: every time a call depends on is known when it is made, as long as
// Shown calls are given to the class only once the game's clock has passed them.
static Result Run(double fps, double cpu_ms, double gpu_ms, bool hold, int spike_every = 0, double spike_ms = 0) {
    const auto ms = [](double v) { return duration_cast<nanoseconds>(duration<double, std::milli>(v)); };
    FS pacing;
    const nanoseconds period = fps ? nanoseconds(long(1e9 / fps)) : nanoseconds(0);
    const int count = 3000;
    FS::Time now{seconds(10)}, gpu_free = now, next = now;
    std::vector<FS::Time> start(count + 1), ready(count + 1), slot(count + 1), after(count + 1);
    int told_ready = 0, told_shown = 0;
    const auto tell = [&](FS::Time until, int last) {
        for (;;) { // in the order of time
            const bool r = told_ready < last && ready[told_ready + 1] <= until;
            const bool s = told_shown < last && slot[told_shown + 1] <= until;
            if (r && (!s || ready[told_ready + 1] <= slot[told_shown + 1])) {
                ++told_ready;
                pacing.Ready(told_ready, ready[told_ready]);
            } else if (s) {
                ++told_shown;
                pacing.Shown(told_shown, slot[told_shown], after[told_shown], period);
            } else {
                break;
            }
        }
    };
    for (int id = 1; id <= count; ++id) {
        tell(now, id - 1);
        if (hold) {
            now = std::max(now, pacing.Begin(id, now));
        }
        start[id] = now;
        pacing.Started(id, now);
        if (id > 3) { // the buffer of frame id - 3 is free once the next one is on screen
            now = std::max(now, slot[id - 2]);
        }
        now += ms(cpu_ms + (spike_every && id % spike_every == 0 ? spike_ms : 0));
        ready[id] = std::max(now, gpu_free) + ms(gpu_ms);
        gpu_free = ready[id];
        slot[id] = fps ? std::max({ready[id], next, slot[id - 1]}) : std::max(ready[id], slot[id - 1]);
        if (fps) {
            next = Libraries::VideoOut::NextFlipDeadline(next, slot[id], period);
        }
        after[id] = next;
    }
    double latency = 0;
    int late = 0;
    const int from = count / 2;
    for (int id = from; id <= count; ++id) {
        latency += duration<double, std::milli>(slot[id] - start[id]).count();
        late += fps && slot[id] - slot[id - 1] > period + period / 4;
    }
    return {latency / (count - from + 1), (count - from) / duration<double>(slot[count] - slot[from]).count(), double(late)};
}

static void Check(bool ok, const char* what) {
    if (!ok) {
        std::printf("FAILED: %s\n", what);
        std::exit(1);
    }
}

int main() {
    for (const double fps : {30., 60., 144., 240.}) {
        const double period = 1000 / fps;
        const Result off = Run(fps, 1.2, 1.4, false), on = Run(fps, 1.2, 1.4, true);
        std::printf("%3.0f FPS: start to screen %.1f ms, held %.1f ms; %.1f FPS, %.0f late\n", fps, off.latency_ms,
                    on.latency_ms, on.fps, on.late);
        Check(off.latency_ms > 1.9 * period, "without the hold frames wait in the queue");
        Check(on.latency_ms < 2.6 + 1.5 + 0.2, "held: the work and the margin");
        Check(on.fps > fps * 0.999 && on.late == 0, "the limit's rate is kept");
    }
    // a frame that takes three quarters of the period on each side: still every slot
    const Result heavy = Run(60, 12, 12, true);
    std::printf("heavy: %.1f ms, %.1f FPS, %.0f late\n", heavy.latency_ms, heavy.fps, heavy.late);
    Check(heavy.fps > 59.9 && heavy.late == 0, "work longer than a period, CPU and GPU side by side");
    // too slow for the limit: nothing is lost by the hold
    const Result slow = Run(60, 5, 21, false), slow_on = Run(60, 5, 21, true);
    std::printf("slow: %.1f FPS, held %.1f FPS\n", slow.fps, slow_on.fps);
    Check(slow_on.fps > slow.fps * 0.995, "below the limit the rate stays");
    // no limit: no hold
    const Result free_off = Run(0, 1.2, 1.4, false), free_on = Run(0, 1.2, 1.4, true);
    Check(free_on.fps == free_off.fps && free_on.latency_ms == free_off.latency_ms, "without a limit nothing changes");
    // now and then a slow frame: it is late itself, the ones after it are not
    const Result spikes = Run(144, 1.2, 1.4, true, 200, 5);
    std::printf("spikes: %.1f ms, %.1f FPS, %.0f late of %d slow\n", spikes.latency_ms, spikes.fps, spikes.late, 1500 / 200 + 1);
    Check(spikes.late <= 1500 / 200 + 1, "one late frame for each slow one");
    std::puts("frame start: ok");
}
