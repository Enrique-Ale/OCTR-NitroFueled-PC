"""Compares the kart traces of tools/fps_bench.py's runs (BB_KART_TRACE lines, src/runtime_item_lead.c).

    python tools/fps_compare.py <bench folder> [--player 0] [--reference 30] [--json report.json]

For each run: every kart's falls (the kart drops --fall-depth below where it was in the last two
seconds, or moves faster than --teleport units a second between two samples: the game put it back
on the track) with the race time and place, and how far each kart went. Against the reference
limit (the lowest one by default, best 30 = the PS4's rate): how far the player's kart is from the
same race time of the reference run (it gets the same inputs at the same race time). Several runs
of one limit give the noise: a gap between limits only means something when it is clearly above
the gap between runs of the same limit.

With the ground fields (current builds): how much of the race each kart spent on the ground, and how
much of that with the gravity pulling it into a slope or a wall (more than --tilt degrees from
straight down): the "magnet" of pipes and banked turns. Above 30 FPS the ground test runs more
often; if it holds karts longer, these shares grow with the frame rate.

Positions are the game's units; Z is up (the kart's gravity in the air is 0 0 -1).
SPDX-License-Identifier: GPL-2.0-or-later
"""
import argparse
import json
import math
import re
import statistics
import sys
from bisect import bisect_left
from pathlib import Path

LINE = re.compile(r'^Kart trace: wall (\d+) clock ([\d.]+)(.*)$')
NUM = r'(-?[\d.]+(?:e-?\d+)?|-?nan|-?inf)'
# slot x y z [ground nx ny nz gx gy gz gsize] here|remote name
ENTRY = re.compile(r'^\s*(\d+) ' + ' '.join([NUM] * 3) + r'(?: (-?\d) ' + ' '.join([NUM] * 7) + r')? (here|remote) ?(.*)$')
UP = 2
NAME = re.compile(r'fps(\d+)-(\d+)\.log$')


def parse(text):
    """{slot: {'name': str, 't': [race seconds], 'p': [(x, y, z)]}} from a game log."""
    karts = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        clock = float(m[2])
        for part in m[3].split(' | ')[1:] if m[3].startswith(' | ') else []:
            e = ENTRY.match(part)
            if not e:
                continue
            kart = karts.setdefault(int(e[1]), {'name': e[14].strip() or '?', 't': [], 'p': [], 'ground': [],
                                                'gravity': []})
            if kart['t'] and clock <= kart['t'][-1]:
                continue  # a pause, or the clock read twice
            kart['t'].append(clock)
            kart['p'].append((float(e[2]), float(e[3]), float(e[4])))
            if e[5] is not None:
                kart['ground'].append(int(e[5]))
                kart['gravity'].append(tuple(float(v) for v in e.group(9, 10, 11)))
    return karts


def falls(kart, fall_depth, teleport, window=2.0):
    """Race times where the kart fell off the track or was put back on it."""
    events = []
    t, p = kart['t'], kart['p']
    start = 0
    last = -1e9
    for i in range(1, len(t)):
        while t[start] < t[i] - window:
            start += 1
        dt = t[i] - t[i - 1]
        step = math.dist(p[i], p[i - 1])
        high = max(q[UP] for q in p[start:i + 1])  # never empty: a gap longer than the window
        what = None
        if dt > 0 and step / dt > teleport and dt < 1.0:
            what = 'put back'
        elif high - p[i][UP] > fall_depth:
            what = 'fell'
        if what and t[i] - last > 3.0:  # one event per fall: the drop and the putting back
            events.append({'t': round(t[i], 2), 'what': what, 'at': [round(v) for v in p[i - 1]]})
            last = t[i]
    return events


def hold(kart, tilt=10.0):
    """Shares of the trace on the ground, and on the ground with the gravity tilted into the surface."""
    if not kart.get('ground'):
        return None
    cos = math.cos(math.radians(tilt))
    on = [i for i, g in enumerate(kart['ground']) if g == 1]
    tilted = [i for i in on if -kart['gravity'][i][UP] < cos]
    n = len(kart['ground'])
    return {'ground': round(len(on) / n, 3), 'pulled_into_surface': round(len(tilted) / n, 3)}


def air_gravity(kart, samples=6):
    """The median vertical acceleration of the kart's flights (units/s2, down positive), and how many there were."""
    found, flight = [], []
    for i, ground in enumerate([*kart.get('ground', []), 1]):
        if ground == 0:
            flight.append(i)
            continue
        inside, flight = flight[1:-1], []   # the first and last samples can be half on the ground
        if len(inside) < samples:
            continue
        a, b, c = inside[0], inside[len(inside) // 2], inside[-1]
        t, z = kart['t'], kart['p']
        if t[c] - t[a] > 2:
            continue
        rise, fall = (z[b][UP] - z[a][UP]) / (t[b] - t[a]), (z[c][UP] - z[b][UP]) / (t[c] - t[b])
        found.append(-2 * (fall - rise) / (t[c] - t[a]))
    return (round(statistics.median(found)), len(found)) if found else (None, 0)


def travelled(kart, until=None):
    total = 0.0
    for i in range(1, len(kart['t'])):
        if until is not None and kart['t'][i] > until:
            break
        step = math.dist(kart['p'][i], kart['p'][i - 1])
        if step / max(kart['t'][i] - kart['t'][i - 1], 1e-3) < 20000:  # not a putting back
            total += step
    return total


def at(kart, time):
    """The kart's position at a race time, linear between samples; None outside the trace."""
    t = kart['t']
    i = bisect_left(t, time)
    if i == 0 or i >= len(t):
        return kart['p'][i] if i < len(t) and t[i] == time else None
    a, b = t[i - 1], t[i]
    w = (time - a) / (b - a) if b > a else 0.0
    return tuple(pa + (pb - pa) * w for pa, pb in zip(kart['p'][i - 1], kart['p'][i]))


def gap(kart, reference, step=0.5):
    """[(race time, distance)] between two runs of one kart, every step seconds of the shared race."""
    if not kart['t'] or not reference['t']:
        return []
    end = min(kart['t'][-1], reference['t'][-1])
    out, time = [], max(kart['t'][0], reference['t'][0])
    while time <= end:
        a, b = at(kart, time), at(reference, time)
        if a and b:
            out.append((round(time, 2), math.dist(a, b)))
        time += step
    return out


def load(folder):
    runs = []
    for path in sorted(Path(folder).glob('fps*-*.log')):
        m = NAME.search(path.name)
        if not m or path.name.endswith('.stdout.log'):
            continue
        karts = parse(path.read_text(encoding='utf-8', errors='replace'))
        runs.append({'fps': int(m[1]), 'run': int(m[2]), 'file': path.name, 'karts': karts})
    return runs


def report(runs, player=0, reference=None, fall_depth=1500.0, teleport=30000.0):
    if not runs:
        return {'error': 'no fps*-*.log with kart traces'}
    reference = reference or min(r['fps'] for r in runs)
    refs = [r for r in runs if r['fps'] == reference]
    result = {'reference_fps': reference, 'runs': []}
    for run in runs:
        entry = {'fps': run['fps'], 'run': run['run'], 'file': run['file'], 'karts': {}}
        for slot, kart in sorted(run['karts'].items()):
            entry['karts'][slot] = {'name': kart['name'], 'race_seconds': round(kart['t'][-1], 1) if kart['t'] else 0,
                                    'travelled': round(travelled(kart)),
                                    'falls': falls(kart, fall_depth, teleport), 'hold': hold(kart),
                                    'air_gravity': air_gravity(kart)}
        entry['falls_total'] = sum(len(k['falls']) for k in entry['karts'].values())
        entry['bot_falls'] = sum(len(k['falls']) for s, k in entry['karts'].items() if s != player)
        mine = run['karts'].get(player)
        for ref in refs:
            if ref is run or not mine or player not in ref['karts']:
                continue
            g = gap(mine, ref['karts'][player])
            if g:
                entry.setdefault('player_gap', {})[f"vs fps{ref['fps']}-{ref['run']}"] = {
                    'max': round(max(d for _, d in g)), 'at_max': max(g, key=lambda x: x[1])[0],
                    'mean': round(sum(d for _, d in g) / len(g)),
                    'at_10s': next((round(d) for t, d in g if t >= 10), None),
                    'at_30s': next((round(d) for t, d in g if t >= 30), None)}
        result['runs'].append(entry)
    by_fps = {}
    for entry in result['runs']:
        s = by_fps.setdefault(entry['fps'], {'runs': 0, 'bot_falls': 0, 'player_falls': 0, 'ground': [], 'pulled': []})
        s['runs'] += 1
        for k in entry['karts'].values():
            if k['hold']:
                s['ground'].append(k['hold']['ground'])
                s['pulled'].append(k['hold']['pulled_into_surface'])
        s['bot_falls'] += entry['bot_falls']
        s['player_falls'] += entry['falls_total'] - entry['bot_falls']
    for s in by_fps.values():
        s['ground'] = round(sum(s['ground']) / len(s['ground']), 3) if s['ground'] else None
        s['pulled'] = round(sum(s['pulled']) / len(s['pulled']), 3) if s['pulled'] else None
    result['by_fps'] = by_fps
    return result


def print_report(rep, out=sys.stdout):
    if 'error' in rep:
        print(rep['error'], file=out)
        return
    print(f"Reference: {rep['reference_fps']} FPS", file=out)
    print('FPS  runs  bot falls  player falls  on ground  pulled into surface', file=out)
    for fps, s in sorted(rep['by_fps'].items()):
        print(f"{fps:>4} {s['runs']:>5} {s['bot_falls']:>10} {s['player_falls']:>13} {s['ground']!s:>10} "
              f"{s['pulled']!s:>20}", file=out)
    for entry in rep['runs']:
        print(f"\n{entry['file']} ({entry['fps']} FPS)", file=out)
        for name, g in entry.get('player_gap', {}).items():
            print(f"  player {name}: max {g['max']} at {g['at_max']} s, mean {g['mean']}, "
                  f"10 s {g['at_10s']}, 30 s {g['at_30s']}", file=out)
        for slot, kart in entry['karts'].items():
            falls_text = ', '.join(f"{f['what']} {f['t']} s at {f['at']}" for f in kart['falls']) or 'no falls'
            held = kart['hold']
            held_text = f"; ground {held['ground']:.0%}, pulled {held['pulled_into_surface']:.0%}" if held else ''
            pull, flights = kart['air_gravity']
            if flights:
                held_text += f'; gravity in the air {pull} ({flights} flights)'
            print(f"  {slot} {kart['name']}: {kart['travelled']} units in {kart['race_seconds']} s; {falls_text}"
                  f"{held_text}", file=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--player', type=int, default=0, help='the player kart\'s slot (default 0)')
    parser.add_argument('--reference', type=int, help='the frame limit to compare with (default the lowest)')
    parser.add_argument('--fall-depth', type=float, default=1500.0)
    parser.add_argument('--teleport', type=float, default=30000.0, help='units a second taken as being put back')
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    rep = report(load(args.folder), args.player, args.reference, args.fall_depth, args.teleport)
    print_report(rep)
    if args.json:
        args.json.write_text(json.dumps(rep, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
