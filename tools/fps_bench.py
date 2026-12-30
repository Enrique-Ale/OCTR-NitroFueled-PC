"""One recorded route at several frame-rate limits: does the race play the same at 30, 60, 144, 240 FPS?

Record the route once (a throwaway profile; F9 on the title screen, play to the race and through it,
F9 again, close the game):

    python tools/fps_bench.py --port <package> --game <game> --record route.pad

Then play it back at each limit, offline, with every kart's position in the log 30 times a second:

    python tools/fps_bench.py --port <package> --game <game> --route route.pad --fps 30 60 144 240 [--runs 3]
    python tools/fps_compare.py out/fps_bench

The route's menu part follows the wall clock; from the race on it follows the race clock (its
"race" line, src/runtime_pad.c), so the inputs land at the same race time whatever the frame rate
or the load time. The playback starts --start-delay seconds after the game's first "Perf:" line:
the title screen waits for a press, so start the recording there too. Each run gets a new copy of
--save (or an empty profile) so the menus are the same every time; nothing is written to the
profile you play from. Bots are not driven by the route: a race with AI racers shows what the
frame rate does to them too (tools/fps_compare.py counts their falls).

Writes <out>/fps<limit>-<n>.log (the game's whole output) and <out>/runs.json.
SPDX-License-Identifier: GPL-2.0-or-later
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = os.name == 'nt'
TRACE = re.compile(r'^Kart trace: wall \d+ clock ([\d.]+)')


def settings(port, renderer, fps, extra):
    """The package's default bbport.ini with this run's frame limit, offline and windowed."""
    default = port / 'bbport.default.ini'
    base = default.read_text(encoding='utf-8', errors='replace').splitlines() if default.is_file() else []
    forced = {'fps_limit': str(fps), 'online': '0', 'fullscreen': '0', 'borderless': '0', 'cloud_sync': '0',
              'perf_reports': '0', 'online_name': '', 'user_name': 'Bench'}
    if renderer:
        forced['renderer'] = renderer
    forced.update(extra)
    lines = [line for line in base if line.partition('=')[0].strip() not in forced]
    return '\n'.join(lines + [f'{k}={v}' for k, v in forced.items()]) + '\n'


def fresh_data(folder, save):
    if folder.exists():
        shutil.rmtree(folder)
    if save:
        shutil.copytree(save, folder)
    else:
        folder.mkdir(parents=True)


def launch(port, game, data, env_extra, sink):
    python = port / 'python' / 'python.exe'
    command = [str(python) if python.is_file() else sys.executable, '-X', 'utf8', str(port / 'run.py')]
    env = dict(os.environ, BB_DATA_DIR=str(data), BB_GAME_DIR=str(game), BB_LANGUAGE='1', BB_USER_NAME='Bench',
               BB_ONLINE='0', BB_PERF_LOG='1', **env_extra)
    return subprocess.Popen(command, cwd=str(port), env=env, stdout=sink, stderr=subprocess.STDOUT)


def stop(child):
    if child.poll() is None:
        if WINDOWS:
            subprocess.run(['taskkill', '/PID', str(child.pid), '/T', '/F'], capture_output=True)
        else:
            child.terminate()
    child.wait()


def game_log(data, fallback):
    found = sorted(data.glob('last_run*.log'))
    return found[0] if found else fallback


def race_seconds(text):
    """The last race clock in the log's kart trace."""
    last = 0.0
    for line in text.splitlines():
        m = TRACE.match(line)
        if m:
            last = float(m[1])
    return last


def record(args):
    out = args.out.resolve()
    data = out / 'data-record'
    fresh_data(data, args.save)
    (data / 'bbport.ini').write_text(settings(args.port, args.renderer, args.record_fps, {}), encoding='utf-8')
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
    print(f'{len(lines) - len(race)} samples' + (f', race clock from {race[0][5:]} ms' if race else
                                                 ', no race line (the race never started while recording)'))


def run_once(args, fps, index):
    out = args.out.resolve()
    data = out / f'data-fps{fps}-{index}'
    fresh_data(data, args.save)
    (data / 'bbport.ini').write_text(settings(args.port, args.renderer, fps, dict(args.ini)), encoding='utf-8')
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
              'replay_followed_race': 'pad replay follows the race clock' in text, 'finished': bool(finished)}
    if not args.keep_data:
        shutil.rmtree(data, ignore_errors=True)
    return result


def pair(text):
    if '=' not in text:
        raise argparse.ArgumentTypeError('KEY=VALUE')
    return tuple(text.split('=', 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=Path, required=True, help='the portable package (run.py)')
    parser.add_argument('--game', type=Path, required=True, help='the game folder (CUSA13795-1.21)')
    parser.add_argument('--record', type=Path, help='record a route into this file instead of playing one')
    parser.add_argument('--record-fps', type=int, default=30, help='frame limit while recording (default 30)')
    parser.add_argument('--route', type=Path, help='the recorded route to play')
    parser.add_argument('--fps', type=int, nargs='+', default=[30, 60, 144, 240])
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--renderer', help='native, d3d11 or shadps4 (default: the package\'s)')
    parser.add_argument('--save', type=Path, help='a profile folder copied for every run (default: empty)')
    parser.add_argument('--start-delay', type=float, default=45,
                        help='seconds after the first Perf: line before the playback starts (default 45)')
    parser.add_argument('--seconds', type=float, default=0, help='stop at this race time (0: when the route ends)')
    parser.add_argument('--trace-hz', type=int, default=30)
    parser.add_argument('--timeout', type=float, default=900)
    parser.add_argument('--ini', type=pair, action='append', default=[], help='KEY=VALUE for bbport.ini')
    parser.add_argument('--env', type=pair, action='append', default=[], help='KEY=VALUE for the environment')
    parser.add_argument('--out', type=Path, default=ROOT / 'out' / 'fps_bench')
    parser.add_argument('--keep-data', action='store_true', help='keep each run\'s data folder')
    args = parser.parse_args()
    args.port, args.game = args.port.resolve(), args.game.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.record:
        return record(args)
    if not args.route or not args.route.is_file():
        parser.error('--route FILE (recorded with --record) is needed')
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
