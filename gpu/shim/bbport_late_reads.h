// Copies of the depth target left unmade: whose destination is read later all the same.
#pragma once
#include <algorithm>
#include <vector>

namespace BbCopies {
/// The engine copies the scene's depth each frame for the shaders that read it. Most read it while it
/// still is what the depth target holds, so they get the depth target itself and the copy need not be
/// made. Some tracks (ice, seen through) read it again once depth has been written: those need the
/// copy, made before that write. Nothing tells them beforehand, so they are learned: a destination
/// read without its copy keeps its copies from then on, until nothing has read it for `Keeps` copies.
template <class Key>
class LateReads {
    struct Entry {
        Key key;
        int left;          // copies it is still kept for without another late read
        bool unread;       // its copy was made, and not read since
        bool after_clear;  // read after the depth was cleared too: that clear must not drop it
    };
    std::vector<Entry> entries;
    Entry* Find(Key key) {
        const auto it = std::find_if(entries.begin(), entries.end(), [&](const Entry& e) { return e.key == key; });
        return it == entries.end() ? nullptr : &*it;
    }

public:
    static constexpr int Keeps = 600;

    bool Empty() const {
        return entries.empty();
    }
    template <class F>
    void Each(F&& f) const {
        for (const Entry& e : entries) {
            f(e.key);
        }
    }
    /// Read while it misses its copy.
    void Missed(Key key) {
        if (Entry* e = Find(key)) {
            e->left = Keeps;
            e->after_clear = true;
        } else {
            entries.push_back({key, Keeps, false, false});
        }
    }
    /// The depth is about to be written, after it was read in the place of a copy into `key` (asked
    /// once a copy): whether that copy has to be made now, instead of being forgotten.
    bool Keep(Key key) {
        Entry* e = Find(key);
        if (!e) {
            return false;
        }
        if (--e->left <= 0) {
            entries.erase(entries.begin() + (e - entries.data()));
            return false;
        }
        return true;
    }
    /// Whether a kept copy may be forgotten when the depth is cleared.
    bool DropAtClear(Key key) {
        const Entry* e = Find(key);
        return !e || !e->after_clear;
    }
    /// A kept copy was made.
    void Made(Key key) {
        if (Entry* e = Find(key)) {
            e->unread = true;
        }
    }
    /// Read with its copy in it.
    void Read(Key key) {
        if (Entry* e = Find(key); e && e->unread) {
            e->unread = false;
            e->left = Keeps;
        }
    }
};
} // namespace BbCopies
