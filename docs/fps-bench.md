# Frame-rate bench: one route at 30, 60, 144 and 240 FPS

`docs/fps-audit.md` checks the physics corrections offline, one native function at a time. This
bench checks a whole race in the game: the same recorded line at several frame-rate limits, with
every kart's position (bots too) in the log, then a comparison against 30 FPS, the PS4's rate.

Players report what offline tests do not cover: on Sewer Speedway the pipes pull the kart harder
above 30 FPS, and on the shortcut of Hot Air Skyway the bots fall at high FPS but not at 30.

## Use

`<package>` is the Windows package's folder, the Linux AppImage or a built checkout.

1. Record the route once, with no saves (or `--save` a copy of a `user/savedata` folder):

       python tools/fps_bench.py --port <package> --game <CUSA13795-1.21> --record route.pad

   F9 on the title screen, go to the race (Single Race, the track, AI racers on) and drive it,
   F9 again, close the game. The route gets a `race MS` line when the race clock starts.
2. Play it back at each limit (each run starts from the same saves; the caches are kept):

       python tools/fps_bench.py --port <package> --game <CUSA13795-1.21> --route route.pad --fps 30 60 144 240 --runs 3

3. Compare:

       python tools/fps_compare.py out/fps_bench --json out/fps_bench/report.json

## What the game does for it

- `BB_PAD_RECORD` / `BB_PAD_REPLAY` (`src/runtime_pad.c`): the recording's menu part plays on
  the wall clock. From its `race` line the playback lets go of everything until the race clock
  starts, then drives the recorded line (`at CLOCK_MS x y z stick`, 20 a second): accelerator held,
  stick towards a point 0.35 s ahead, decided 30 times a second at any frame rate
  (`src/pad_route.h`). It does not repeat the inputs: the first try of the bench did, and the kart
  got stuck in the first section of Sewer Speedway. Hops, drifts, boosts and items are left out, so the
  player's race is slower than the recording; compare it between limits, not with the recording. On Hot Air Skyway
  it cannot clear the jump that needs a hop and keeps falling there: read only the bots on that track. A run
  ends at the recorded race's time even when the kart is stuck.
- `BB_KART_TRACE=1`, `BB_KART_TRACE_HZ=30` (`src/runtime_item_lead.c`, up to 240): `Kart trace: wall MS
  clock S` then ` | slot x y z ground nx ny nz gx gy gz gsize here|remote name` per kart. From the kart
  controller (the component the native motion code gets in rdi, USA 1.21 addresses):
  - `ground` = `+0x214`, set by the contact test `0xe55c70` when the kart is within a fixed distance
    of a surface whose normal is steep enough (materials with byte `+0x23 & 8`, such as pipes, skip
    the slope limit); `0xe2f860` closes the update;
  - `n` = ground normal `+0x208` (0 0 1 without a contact);
  - `g`, `gsize` = the gravity `0xe48540` chose (`+0x1b0` unit direction, `+0x1bc` size), passed to
    the physics at `0xe4860e`. On the ground it points into the surface (minus the normal, or 80 %
    into it and 20 % down on some materials) instead of down; in the air it is 0 0 -1.

  The ground test and that choice run once per update: 30 times a second at 30 FPS, 240 at 240.
  That is the suspected "magnet": more updates on a ramp's lip or a pipe's wall keep the kart pulled
  into the surface for longer. The trace is a snapshot per sample, not every update; use
  `--trace-hz 240` for a short stretch to see each update at 240 FPS.

## Reading the result

- Bot falls per limit: a kart that drops 1500 units below where it was in the last two seconds,
  or moves faster than 30000 units a second (put back on the track), with time and place.
- Share of samples on the ground, and on the ground with the gravity more than 10 degrees from
  straight down (pulled into a slope, a bank or a pipe's wall), averaged over the karts.
- Gravity in the air: the curve of each kart's flights. First bench (Sewer Speedway, player only): 4535, 4511,
  4545 and 4549 units/s2 at 30, 60, 144 and 240 FPS, so it does not depend on the frame rate.
- The player's gap to the 30 FPS run at the same race time. Runs of the same limit give the noise:
  only a gap clearly above it says the frame rate changed the race.

## First result: Hot Air Skyway, 2026-12-30

One run a limit (RTX 5080, Linux, build 1a9bc99, 7 bots, 30 samples a second). At the shortcut's
jump (x -6300, y -3300 to -4900) the bots hop at the lip, and the higher the frame rate, the earlier:

| FPS | bot jumps before 240 s | median take-off x | top of the jump, z | falls |
|---|---|---|---|---|
| 30 | 22 | -6223 | 1501 | 1 |
| 60 | 21 | -6316 | 1469 | 0 |
| 144 | 25 | -6382 | 1459 | 4 |
| 240 | 24 | -6407 | 1454 | 3 |

After the bots' own race (slower, no boosts) 30 FPS cleared 7 of 7 jumps; at 240 FPS 309 of 334 fell, the same karts
again and again. Speed on the ramp and gravity in the air are the same; the take-off place is not. The `Native AI:
control` lines show why: the press goes out at one update, then a fixed 1/30 s passes, then the kart leaves the
ground at the next update: 2 updates at 30 FPS (67 ms), 9 at 240 (37 ms); and the place itself is noticed up to
an update late. `time_route_hop` (`src/runtime_race_options.c`) waits the difference for the game's own bots.
`--env BB_AI_HOP_TIMING=0` plays the native hop, to compare. Not checked in the game yet.

This is not the pipes' pull: that is still open.

Nothing here changes a normal launch: the game only reads these variables when they are set.
