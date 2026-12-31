/* Follows the line a player drove (BB_PAD_REPLAY, runtime_pad.c): steers the kart towards a point a
 * little ahead on it. Repeating the recorded inputs does not repeat a race: a small difference in one
 * turn (another frame rate, a bump from a bot) and every later input comes at the wrong place.
 * Only positions and the kart's up are used, so it works on pipes' walls too. */
#ifndef PAD_ROUTE_H
#define PAD_ROUTE_H
#include <math.h>
#include <stdlib.h>
#include <string.h>

#define ROUTE_TICK (1.0f / 30.0f)   /* steers at this rate at any frame rate: the runs only differ in the game */
#define ROUTE_AHEAD 0.35f           /* seconds ahead at the kart's speed */
#define ROUTE_AHEAD_MIN 300.0f      /* units */
#define ROUTE_LOST 3000.0f          /* units from the line: put back on the track, look for it everywhere */

typedef struct { float t, at[3]; int stick; } RoutePoint;   /* race seconds, place, stick (-127..127, right +) */
typedef struct {
    RoutePoint *points; int count, cap;
    int next, stick, moving;        /* the nearest point, the stick now, last[] is set */
    float side, tick, last[3];      /* +1 or -1: which turn a right stick makes; race time of the last decision */
} Route;

static float route_dot(const float *a, const float *b) { return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]; }
static float route_distance(const float *a, const float *b) {
    const float d[3] = {a[0]-b[0], a[1]-b[1], a[2]-b[2]};
    return sqrtf(route_dot(d, d));
}
/* The angle from a to b around up */
static float route_angle(const float *a, const float *b, const float *up) {
    const float cross[3] = {a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]};
    const float au = route_dot(a, up), bu = route_dot(b, up);
    return atan2f(route_dot(cross, up), route_dot(a, b) - au * bu);
}

static int route_add(Route *r, float t, const float at[3], int stick) {
    if (r->count == r->cap) {
        const int cap = r->cap ? r->cap * 2 : 1024;
        RoutePoint *grown = realloc(r->points, (size_t)cap * sizeof *grown);
        if (!grown) return 0;
        r->points = grown, r->cap = cap;
    }
    r->points[r->count++] = (RoutePoint){t, {at[0], at[1], at[2]}, stick};
    return 1;
}

/* Before a playback: which way the recording's kart turned with the stick to the right. 0: not clear. */
static int route_begin(Route *r) {
    static const float up[3] = {0, 0, 1};
    float agree = 0, all = 0;
    for (int i = 2; i + 2 < r->count; i++) {
        const float *a = r->points[i-2].at, *b = r->points[i].at, *c = r->points[i+2].at;
        const float in[3] = {b[0]-a[0], b[1]-a[1], b[2]-a[2]}, out[3] = {c[0]-b[0], c[1]-b[1], c[2]-b[2]};
        if (route_dot(in, in) < 400 || route_dot(out, out) < 400) continue;     /* standing still */
        const float turned = route_angle(in, out, up) * (float)r->points[i].stick;
        agree += turned, all += fabsf(turned);
    }
    r->next = r->stick = r->moving = 0;
    r->tick = -1;
    r->side = agree < 0 ? -1.0f : 1.0f;
    return all > 0 && fabsf(agree) > 0.2f * all;
}

/* The stick (-127..127, right +) for the kart now; done: the end of the line was reached. */
static int route_steer(Route *r, float t, const float at[3], const float up_now[3], int *done) {
    *done = r->count < 2;
    if (*done || (r->tick >= 0 && t >= r->tick && t < r->tick + ROUTE_TICK)) return *done ? 0 : r->stick;
    const float dt = r->tick >= 0 && t > r->tick ? t - r->tick : ROUTE_TICK;
    /* on the grid, so that every rate decides at the same race times */
    r->tick = floorf(t / ROUTE_TICK + 1e-3f) * ROUTE_TICK;
    /* the nearest point, a little ahead of the last one: the line passes the same places every lap */
    int near = r->next;
    float best = route_distance(at, r->points[near].at);
    for (int i = r->next + 1; i < r->count && i <= r->next + 60; i++) {
        const float d = route_distance(at, r->points[i].at);
        if (d < best) best = d, near = i;
    }
    if (best > ROUTE_LOST) for (int i = 0; i < r->count; i++) {
        /* the same lap: within 20 s of where the kart was on the line */
        if (fabsf(r->points[i].t - r->points[r->next].t) > 20) continue;
        const float d = route_distance(at, r->points[i].at);
        if (d < best) best = d, near = i;
    }
    r->next = near;
    float heading[3] = {at[0]-r->last[0], at[1]-r->last[1], at[2]-r->last[2]};
    const float moved = r->moving ? sqrtf(route_dot(heading, heading)) : 0, speed = moved / dt;
    memcpy(r->last, at, sizeof r->last);
    r->moving = 1;
    if (near >= r->count - 2) { *done = 1; return r->stick = 0; }
    if (speed < 150 || speed > 30000) return r->stick = 0;      /* standing, or put back on the track */
    float ahead = speed * ROUTE_AHEAD, along = 0;
    if (ahead < ROUTE_AHEAD_MIN) ahead = ROUTE_AHEAD_MIN;
    int aim = near;
    while (aim + 1 < r->count && along < ahead) along += route_distance(r->points[aim].at, r->points[aim+1].at), aim++;
    const float to[3] = {r->points[aim].at[0]-at[0], r->points[aim].at[1]-at[1], r->points[aim].at[2]-at[2]};
    float up[3] = {up_now[0], up_now[1], up_now[2]};
    if (!(route_dot(up, up) > 0.5f)) up[0] = up[1] = 0, up[2] = 1;
    float stick = r->side * route_angle(heading, to, up) * 2.5f * 127.0f;   /* full at 23 degrees */
    return r->stick = (int)(stick > 127 ? 127 : stick < -127 ? -127 : stick);
}
#endif
