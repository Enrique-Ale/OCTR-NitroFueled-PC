// The D3D11 renderer's waiting copies, against the same work with every copy made at once: whatever
// a draw reads has to be the same. No Direct3D needed.
#include "../gpu/shim/d3d11/copy_queue.h"
#include <cassert>
#include <cstdio>
#include <random>

struct Surface {
    int value = 0; // what is drawn
};
struct Copy {
    Surface *src, *dst;
};
static int made = 0;
static const auto make = [](const Copy& c) {
    c.dst->value = c.src->value;
    made++;
};
using Queue = CopyQueue<Surface, Copy>;
static void Add(Queue& q, Surface& a, Surface& b) {
    q.Add(&a, &b, true, Copy{&a, &b}, make);
}

static void Rules() {
    Queue q;
    Surface a{1}, b{2}, c{3};
    Add(q, a, b);
    assert(b.value == 2); // waits
    q.BeforeRead(&b, make);
    assert(b.value == 1 && made == 1);
    Add(q, a, b);
    Add(q, a, b); // covers the one before
    assert(q.dropped == 1);
    q.BeforeWrite(&a, make);
    a.value = 9;
    assert(b.value == 1 && made == 2);
    Add(q, a, b);
    Add(q, b, c); // reads b: its copy is made
    assert(b.value == 9 && c.value == 3);
    q.BeforeClear(&c, false, make);
    assert(q.dropped == 2 && made == 3 && q.List().empty());
}

// depth copied, read as the depth target, then written and cleared, each frame
static void Depth() {
    Queue q;
    Surface z{0}, d{-1};
    made = 0;
    int wrong = 0;
    const auto frame = [&](int n, bool late) {
        z.value = n;
        Add(q, z, d);
        assert(q.DepthFor(&d) == &z);
        q.DepthReadFor(&d);
        q.BeforeWrite(&z, make);
        z.value = n + 1000;
        if (late) {
            q.BeforeRead(&d, make);
            wrong += d.value != n;
        }
        q.BeforeClear(&z, true, make);
    };
    for (int n = 1; n <= 100; n++) frame(n, false);
    assert(made == 0); // no frame needed the copy
    for (int n = 101; n <= 200; n++) frame(n, true);
    assert(wrong == 1 && q.missed == 1 && made == 99); // learned from the first
    for (int n = 201; n <= 2000; n++) frame(n, false);
    assert(made < 99 + 601); // and given up again
    const int before = made;
    frame(2001, false);
    assert(made == before);
}

// read only after the clear
static void AfterClear() {
    Queue q;
    Surface z{0}, d{-1};
    int wrong = 0;
    for (int n = 1; n <= 50; n++) {
        z.value = n;
        Add(q, z, d);
        q.DepthReadFor(&d);
        q.BeforeClear(&z, true, make);
        z.value = 0;
        q.BeforeRead(&d, make);
        wrong += d.value != n;
    }
    assert(wrong == 2); // the first tells it is read late, the second that the clear does not end it
}

static void Random() {
    std::mt19937 rng(7);
    const auto pick = [&](int n) { return int(rng() % n); };
    Queue q;
    Surface lazy[6], now[6];
    std::vector<const Surface*> watched;
    std::uint64_t seen = ~0ull;
    int copies = 0;
    made = 0;
    for (int step = 0; step < 400000; step++) {
        const int i = pick(6), j = pick(6);
        switch (pick(5)) {
        case 0:
            q.BeforeWrite(&lazy[i], make); // over what it holds
            lazy[i].value = lazy[i].value % 10007 * 31 + step;
            now[i].value = now[i].value % 10007 * 31 + step;
            break;
        case 1:
            q.BeforeClear(&lazy[i], pick(2), make);
            lazy[i].value = now[i].value = step;
            break;
        case 2:
            if (q.changes != seen) { // as the renderer: only these are looked at
                seen = q.changes;
                watched.clear();
                q.Watched([&](const Surface* s) { watched.push_back(s); });
            }
            if (std::find(watched.begin(), watched.end(), &lazy[i]) != watched.end()) {
                q.BeforeRead(&lazy[i], make);
            }
            assert(lazy[i].value == now[i].value);
            break;
        case 3:
            q.BeforeRemade(&lazy[i], make);
            lazy[i].value = now[i].value = 0;
            break;
        default:
            if (i != j) {
                if (pick(4)) {
                    Add(q, lazy[i], lazy[j]);
                } else { // part of it
                    q.Add(&lazy[i], &lazy[j], false, Copy{&lazy[i], &lazy[j]}, make);
                }
                now[j].value = now[i].value;
                copies++;
            }
        }
    }
    q.MakeAll(make);
    for (int i = 0; i < 6; i++) assert(lazy[i].value == now[i].value);
    assert(made < copies && made + int(q.dropped) == copies);
}

int main() {
    Rules();
    Depth();
    AfterClear();
    Random();
    std::puts("PASS: waiting copies give every read what it would have had");
}
