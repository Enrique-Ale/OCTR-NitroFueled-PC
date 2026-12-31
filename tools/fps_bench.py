"""One recorded route at several frame-rate limits: does the race play the same at 30, 60, 144, 240 FPS?

Record the route once (a throwaway profile; F9 on the title screen, play to the race and through it,
F9 again, close the game):

    python tools/fps_bench.py --port <package> --game <game> --record route.pad

Then play it back at each limit, offline, with every kart's position in the log 30 times a second:

    python tools/fps_bench.py --port <package> --game <game> --route route.pad --fps 30 60 144 240 [--runs 3]
    python tools/fps_compare.py out/fps_bench

The route's menu part follows the wall clock. In the race the recording also has the kart's place 20
times a second, and the playback drives that line: the accelerator held and the stick towards it
(src/pad_route.h), without hops, drifts or items: it can get stuck at a jump that needs a hop. A run
ends at the recorded race's time all the same, and the bots are what it measures there. Repeating the inputs themselves does not repeat a race:
after one turn taken a little differently every later input comes at the wrong place. The playback starts --start-delay seconds after the game's first "Perf:" line:
the title screen waits for a press, so start the recording there too. --port is the Windows
package's folder, the Linux AppImage, or a built checkout. Everything runs in <out>/data, never
in the profile you play from: its caches stay between runs (the recording warms them), and its saves go
back to --save (a copy of a user/savedata folder; none: no saves) before each one, so the menus are the
same every time. Bots are not driven by the route: a race with AI racers shows what the
frame rate does to them too (tools/fps_compare.py counts their falls).

Writes <out>/fps<limit>-<n>.log (the game's whole output) and <out>/runs.json.
SPDX-License-Identifier: GPL-2.0-or-later
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = os.name == 'nt'
TRACE = re.compile(r'^Kart trace: wall \d+ clock ([\d.]+)')


def settings(port, renderer, fps, extra):
    """The package's default bbport.ini with this run's frame limit, offline and windowed."""
    base = []
    for default in (port / 'bbport.default.ini', ROOT / 'packaging/windows/portable/bbport.default.ini'):
        if default.is_file():
            base = default.read_text(encoding='utf-8', errors='replace').splitlines()
            break
    # Without the 60 FPS patch every limit would play at the game's own 30.
    forced = {'patch_60fps': '1', 'fps_limit': str(fps), 'online': '0', 'fullscreen': '0', 'borderless': '0',
              'cloud_sync': '0', 'perf_reports': '0', 'online_name': '', 'user_name': 'Bench'}
    if renderer:
        forced['renderer'] = renderer
    forced.update(extra)
    lines = [line for line in base if line.partition('=')[0].strip() not in forced]
    return '\n'.join(lines + [f'{k}={v}' for k, v in forced.items()]) + '\n'


def prepare(args, fps, extra=()):
    """The bench's own data folder: this run's settings, the starting saves, no earlier logs."""
    data = args.out.resolve() / 'data'
    saves = data / 'user' / 'savedata'
    if saves.exists():
        shutil.rmtree(saves)
    if args.save:
        shutil.copytree(args.save, saves)
    else:
        saves.mkdir(parents=True)
    for old in [*data.glob('last_run*.log'), *data.glob('logs/*.log')]:
        old.unlink()
    (data / 'bbport.ini').write_text(settings(args.port, args.renderer, fps, dict(extra)), encoding='utf-8')
    # the AppImage's launcher reads the game folder and "save the log" from here
    (data / 'launcher.ini').write_text(f'game_dir={args.game}\nsave_log=1\ndiscord_rpc=0\n', encoding='utf-8')
    return data


def command(port):
    if port.is_file():
        return [str(port), '--play']  # the AppImage
    if WINDOWS:
        python = port / 'python' / 'python.exe'
        return [str(python) if python.is_file() else sys.executable, '-X', 'utf8', str(port / 'run.py')]
    return ['bash', str(port / 'run.sh')]


def launch(port, game, data, env_extra, sink):
    env = dict(os.environ, BB_DATA_DIR=str(data), BB_GAME_DIR=str(game), BB_LANGUAGE='1', BB_USER_NAME='Bench',
               BB_ONLINE='0', BB_PERF_LOG='1', BB_SAVE_LOG='1', **env_extra)
    return subprocess.Popen(command(port), cwd=str(port.parent if port.is_file() else port), env=env, stdout=sink,
                            stderr=subprocess.STDOUT, start_new_session=not WINDOWS)


def stop(child):
    if child.poll() is None:
        if WINDOWS:
            subprocess.run(['taskkill', '/PID', str(child.pid), '/T', '/F'], capture_output=True)
        else:  # its own process group: run.sh or the AppImage and what they started
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(child.pid, sig)
                    child.wait(timeout=20)
                except ProcessLookupError:
                    break
                except subprocess.TimeoutExpired:
                    continue
                break
    child.wait()


def game_log(data, fallback):
    """run.py's last_run*.log (Windows) or run.sh's logs/<time>.log (BB_SAVE_LOG)."""
    found = sorted([*data.glob('last_run*.log'), *data.glob('logs/*.log')], key=lambda path: path.stat().st_mtime)
    return found[-1] if found else fallback


def race_seconds(text):
    """The last race clock in the log's kart trace."""
    last = 0.0
    for line in text.splitlines():
        m = TRACE.match(line)
        if m:
            last = float(m[1])
    return last


def route_seconds(path):
    """The race time of the recording's last place of the kart, 0 without places."""
    at = re.findall(r'^at (\d+) ', path.read_text(encoding='utf-8', errors='replace'), re.M)
    return max(map(int, at), default=0) / 1000


def record(args):
    out = args.out.resolve()
    data = prepare(args, args.record_fps, args.ini)
    route = args.record.resolve()
    print(f'Recording to {route}: F9 on the title screen, play to the race and through it, F9, close the game.')
    with (out / 'record.log').open('w', encoding='utf-8', errors='replace') as sink:
        child = launch(args.port, args.game, data, {'BB_PAD_RECORD': str(route)}, sink)
        try:
            child.wait()
        except KeyboardInterrupt:
            stop(child)
    text = route.read_text(encoding='utf-8') if route.is_file() else ''
    lines = [line for line in text.splitlines() if line.strip()]
    race = [line for line in lines if line.startswith('race ')]
    places = sum(line.startswith('at ') for line in lines)
    print(f'{len(lines) - len(race) - places} samples, {places} places of the kart' + (f', race clock from {race[0][5:]} ms' if race else
                                                 ', no race line (the race never started while recording)'))


def run_once(args, fps, index):
    out = args.out.resolve()
    data = prepare(args, fps, args.ini)
    pad_file = data / 'pad.txt'
    pad_file.write_text('', encoding='utf-8')
    env = {'BB_PAD_FILE': str(pad_file), 'BB_PAD_REPLAY': str(args.route.resolve()), 'BB_KART_TRACE': '1',
           'BB_KART_TRACE_HZ': str(args.trace_hz), **dict(args.env)}
    log = out / f'fps{fps}-{index}.log'
    started = time.time()
    armed = finished = None
    with (out / f'fps{fps}-{index}.stdout.log').open('w', encoding='utf-8', errors='replace') as sink:
        child = launch(args.port, args.game, data, env, sink)
        try:
            while time.time() - started < args.timeout and child.poll() is None:
                time.sleep(1)
                text = game_log(data, out / f'fps{fps}-{index}.stdout.log').read_text(encoding='utf-8', errors='replace')
                if not armed and re.search(r'^Perf: frames', text, re.M):
                    armed = time.time() + args.start_delay
                if armed and armed <= time.time() and not pad_file.read_text(encoding='utf-8'):
                    pad_file.write_text('replay\n', encoding='utf-8')  # the playback starts (src/runtime_pad.c)
                if 'Runtime: pad replay finished' in text or (args.seconds and race_seconds(text) >= args.seconds):
                    finished = finished or time.time()
                    if time.time() - finished > 3:
                        break
        finally:
            stop(child)
    source = game_log(data, out / f'fps{fps}-{index}.stdout.log')
    text = source.read_text(encoding='utf-8', errors='replace')
    log.write_text(text, encoding='utf-8')
    result = {'fps_limit': fps, 'run': index, 'log': log.name, 'race_seconds': race_seconds(text),
              'replay_followed_race': 'pad replay follows the race clock' in text,
              'drove_line': 'pad replay drives a line' in text, 'finished': bool(finished)}
    return result


def pair(text):
    if '=' not in text:
        raise argparse.ArgumentTypeError('KEY=VALUE')
    return tuple(text.split('=', 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=Path, required=True, help='the Windows package folder, the Linux AppImage or a built checkout')
    parser.add_argument('--game', type=Path, required=True, help='the game folder (CUSA13795-1.21)')
    parser.add_argument('--record', type=Path, help='record a route into this file instead of playing one')
    parser.add_argument('--record-fps', type=int, default=30, help='frame limit while recording (default 30)')
    parser.add_argument('--route', type=Path, help='the recorded route to play')
    parser.add_argument('--fps', type=int, nargs='+', default=[30, 60, 144, 240])
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--renderer', help='native, d3d11 or shadps4 (default: the package\'s)')
    parser.add_argument('--save', type=Path, help='a user/savedata folder copied for every run (default: no saves)')
    parser.add_argument('--start-delay', type=float, default=45,
                        help='seconds after the first Perf: line before the playback starts (default 45)')
    parser.add_argument('--seconds', type=float, default=0, help='stop at this race time (0: as long as the recorded race)')
    parser.add_argument('--trace-hz', type=int, default=30)
    parser.add_argument('--timeout', type=float, default=900)
    parser.add_argument('--ini', type=pair, action='append', default=[], help='KEY=VALUE for bbport.ini')
    parser.add_argument('--env', type=pair, action='append', default=[], help='KEY=VALUE for the environment')
    parser.add_argument('--out', type=Path, default=ROOT / 'out' / 'fps_bench')
    args = parser.parse_args()
    args.port, args.game = args.port.resolve(), args.game.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    args.save = args.save and args.save.resolve()
    if not (args.game / 'eboot.bin').is_file():
        parser.error(f'no eboot.bin in {args.game}')
    if args.record:
        return record(args)
    if not args.route or not args.route.is_file():
        parser.error('--route FILE (recorded with --record) is needed')
    # The driven kart can miss a jump the player hopped over, and never reach the end of the line
    args.seconds = args.seconds or route_seconds(args.route)
    results = []
    for index in range(1, args.runs + 1):
        for fps in args.fps:
            result = run_once(args, fps, index)
            print(json.dumps(result), flush=True)
            results.append(result)
    (args.out / 'runs.json').write_text(json.dumps(results, indent=1), encoding='utf-8')
    print(f'Compare: python tools/fps_compare.py {args.out}')


if __name__ == '__main__':
    main()
