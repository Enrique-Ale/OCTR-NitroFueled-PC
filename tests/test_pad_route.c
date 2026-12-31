/* src/pad_route.h: a made-up kart drives a figure eight for the recording, then follows it at several
 * frame rates, pushed aside at the start and hit on the way, on the ground and on a wall. */
#undef NDEBUG
#include "../src/pad_route.h"
#include <assert.h>
#include <stdio.h>

typedef struct { float at[2], heading, speed; } Kart;
static void drive(Kart *k, int stick, float side, float dt) {
    k->speed += (4000 - k->speed) * dt;
    k->heading += side * (float)stick / 127.0f * 1.8f * dt;
    k->at[0] += cosf(k->heading) * k->speed * dt, k->at[1] += sinf(k->heading) * k->speed * dt;
}
/* wall: the same drive on a vertical plane, whose up is x */
static void place(const Kart *k, int wall, float at[3], float up[3]) {
    at[0] = wall ? 0 : k->at[0], at[1] = wall ? k->at[0] : k->at[1], at[2] = wall ? k->at[1] : 0;
    up[0] = (float)wall, up[1] = 0, up[2] = (float)!wall;
}
static float from_line(const Route *r, const float at[3]) {
    float best = 1e9f;
    for (int i = 0; i < r->count; i++) best = fminf(best, route_distance(at, r->points[i].at));
    return best;
}

int main(void) {
    static const int rates[] = {30, 60, 144, 240};
    for (int side = -1; side <= 1; side += 2) for (int wall = 0; wall <= 1; wall++) {
        Route r = {0};
        Kart k = {{0, 0}, 0, 0};
        float at[3], up[3], placed = -1;
        for (int i = 1; i < 30 * 40; i++) {     /* 40 s: left and right loops over the same crossing */
            const float t = (float)i / 30.0f;
            const int stick = fmodf(t, 16) < 1 ? 0 : fmodf(t, 16) < 8 ? 70 : -70;
            drive(&k, stick, (float)side, 1 / 30.0f);
            place(&k, wall, at, up);
            if (t - placed >= 0.05f) placed = t, assert(route_add(&r, t, at, stick));
        }
        if (!wall) assert(route_begin(&r) && r.side == (float)side);
        for (int f = 0; f < 4; f++) {
            route_begin(&r);
            if (wall) r.side = (float)side;     /* a race has flat turns to tell it from */
            Kart c = {{0, 250}, 0.3f, 0};
            float worst = 0, t = 0;
            int done = 0, hit = 0;
            while (!done && t < 60) {
                t += 1.0f / (float)rates[f];
                place(&c, wall, at, up);
                const int stick = route_steer(&r, t, at, up, &done);
                if (!hit && t > 12) hit = 1, c.at[0] += 400, c.at[1] -= 400, c.speed = 500;
                drive(&c, stick, (float)side, 1.0f / (float)rates[f]);
                if ((t > 4 && t < 12) || t > 16) worst = fmaxf(worst, from_line(&r, at));
            }
            printf("side %+d wall %d %3d FPS: %.1f s, at most %.0f units from the line\n", side, wall, rates[f], t, worst);
            fflush(stdout);
            assert(done && t < 45 && worst < 250);
        }
        free(r.points);
    }
    puts("PASS: recorded line followed at every frame rate");
}
