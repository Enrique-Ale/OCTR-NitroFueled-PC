// The engine's texture copies, made when something needs them (D3D11 renderer; no D3D11 in here).
#pragma once
#include <algorithm>
#include <cstdint>
#include <utility>
#include <vector>

#include "../bbport_late_reads.h"

// A copy between two of our surfaces waits until its destination is read, or until its source or
// destination is about to be drawn to. One whose destination is wholly written first is never made:
// the engine makes a few a frame that nothing reads. A waiting copy's source has no waiting copy into
// it (that one is made when this one is queued), so they can be made in any order.
template <class Surface, class Copy>
class CopyQueue {
public:
    struct Waiting {
        Surface *src, *dst;
        Copy copy;
        bool depth_read = false;  // the depth target was read in its place
    };
    std::uint64_t dropped = 0, depth_reads = 0, missed = 0;

    bool Empty() const { return list.empty() && missing.empty() && late.Empty(); }
    const std::vector<Waiting>& List() const { return list; }
    // The surfaces whose reading matters (BeforeRead, DepthFor); `changes` tells when they may be others.
    std::uint64_t changes = 0;
    template <class Each>
    void Watched(Each&& each) const {
        for (const Waiting& w : list) each(w.dst);
        for (const Surface* s : missing) each(s);
        late.Each(each);
    }

    // `make(copy)` makes one.
    template <class Make>
    void Add(Surface* src, Surface* dst, bool whole, const Copy& copy, Make&& make) {
        BeforeRead(src, make);
        MakeIf([&](const Waiting& w) { return w.src == dst; }, make);
        if (whole) Covered(dst);
        else MakeIf([&](const Waiting& w) { return w.dst == dst; }, make);
        list.push_back({src, dst, copy});
        changes++;
    }
    template <class Make>
    void BeforeRead(const Surface* s, Make&& make) {
        MakeIf([&](const Waiting& w) { return w.dst == s; }, make);
        if (std::find(missing.begin(), missing.end(), s) != missing.end()) {
            missed++;
            late.Missed(s);
            changes++;
        } else {
            late.Read(s);
        }
    }
    // Drawn to, partly or over what it holds.
    template <class Make>
    void BeforeWrite(const Surface* s, Make&& make) {
        ForgetIf([&](const Waiting& w) { return w.src == s && w.depth_read && !late.Keep(w.dst); });
        MakeIf([&](const Waiting& w) { return w.src == s || w.dst == s; }, make);
    }
    // Wholly written (a clear), before it is.
    template <class Make>
    void BeforeClear(const Surface* s, bool depth, Make&& make) {
        if (depth)
            ForgetIf([&](const Waiting& w) { return w.src == s && w.depth_read && late.DropAtClear(w.dst); });
        Covered(s);
        MakeIf([&](const Waiting& w) { return w.src == s; }, make);
    }
    // Its texture goes: what was copied from it is made now.
    template <class Make>
    void BeforeRemade(const Surface* s, Make&& make) { BeforeClear(s, false, make); }
    template <class Make>
    void MakeAll(Make&& make) { MakeIf([](const Waiting&) { return true; }, make); }

    // The depth target holds what the waiting copy into `dst` would put there: null without one.
    Surface* DepthFor(const Surface* dst) const {
        for (const Waiting& w : list)
            if (w.dst == dst) return w.src;
        return nullptr;
    }
    // ... and is read in its place: the copy is not needed unless something reads it after the depth changes.
    void DepthReadFor(const Surface* dst) {
        for (Waiting& w : list)
            if (w.dst == dst && !std::exchange(w.depth_read, true)) depth_reads++;
    }

private:
    std::vector<Waiting> list;            // at most one per destination
    std::vector<const Surface*> missing;  // hold something older than the copy left unmade
    BbCopies::LateReads<const Surface*> late;

    template <class Which>
    void ForgetIf(Which&& which) {
        std::erase_if(list, [&](const Waiting& w) {
            if (!which(w)) return false;
            changes++;
            if (std::find(missing.begin(), missing.end(), w.dst) == missing.end()) missing.push_back(w.dst);
            return true;
        });
    }
    void Covered(const Surface* s) {
        std::erase(missing, s);
        dropped += std::erase_if(list, [&](const Waiting& w) { return w.dst == s; });
    }
    template <class Which, class Make>
    void MakeIf(Which&& which, Make&& make) {
        for (std::size_t i = 0; i < list.size();) {
            if (!which(list[i])) {
                i++;
                continue;
            }
            const Waiting w = list[i];
            list.erase(list.begin() + i);
            make(w.copy);
            std::erase(missing, w.dst);
            if (w.depth_read) late.Made(w.dst);
        }
    }
};
