"""tools/fps_bench.py: the launch, the settings and the saves of each run, with a stand-in for the game."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

GAME = r"""#!/bin/bash
grep -E "^(fps_limit|patch_60fps|online)=" "$BB_DATA_DIR/bbport.ini"
ls "$BB_DATA_DIR/user/savedata"
echo played > "$BB_DATA_DIR/user/savedata/changed"
mkdir -p "$BB_DATA_DIR/logs"
exec > "$BB_DATA_DIR/logs/run.log" 2>&1
echo "Perf: frames 30 ms 1000.0 worst 34.0"
until grep -q replay "$BB_PAD_FILE"; do sleep 0.1; done
echo "Runtime: pad replay follows the race clock from 1000 ms"
echo "Kart trace: wall 1 clock 12.500 | 0 1 2 3 here Bench"
echo "Runtime: pad replay finished"
sleep 300 & echo $! > "$BB_DATA_DIR/child.pid"; wait
"""


@unittest.skipIf(os.name == 'nt', 'the stand-in is a shell script')
class FpsBench(unittest.TestCase):
    def test_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            top = Path(folder)
            for name in ('port', 'game', 'save'):
                (top / name).mkdir()
            (top / 'port/run.sh').write_text(GAME)
            (top / 'game/eboot.bin').write_text('')
            (top / 'save/start').write_text('')
            (top / 'route.pad').write_text('0 0 128 128 128 128 0 0\n')
            subprocess.run([sys.executable, str(ROOT / 'tools/fps_bench.py'), '--port', str(top / 'port'), '--game',
                            str(top / 'game'), '--route', str(top / 'route.pad'), '--save', str(top / 'save'), '--fps',
                            '30', '144', '--start-delay', '0', '--out', str(top / 'out'), '--timeout', '30'],
                           check=True, capture_output=True, timeout=90)
            runs = json.loads((top / 'out/runs.json').read_text())
            self.assertEqual([r['fps_limit'] for r in runs], [30, 144])
            for run in runs:
                self.assertTrue(run['finished'] and run['replay_followed_race'])
                self.assertEqual(run['race_seconds'], 12.5)
                shown = (top / f"out/fps{run['fps_limit']}-1.stdout.log").read_text().split()
                self.assertIn(f"fps_limit={run['fps_limit']}", shown)
                self.assertIn('patch_60fps=1', shown)
                self.assertIn('online=0', shown)
                self.assertIn('start', shown)
                self.assertNotIn('changed', shown)      # the first run's save did not reach the second
            stat = Path('/proc', (top / 'out/data/child.pid').read_text().strip(), 'stat')
            state = stat.read_text().rsplit(')', 1)[1].split()[0] if stat.exists() else 'gone'
            self.assertIn(state, ('gone', 'Z'))         # the whole process group ended

    def test_stuck_kart(self):
        """A kart that never reaches the end of the line: the run ends at the recorded race's time."""
        with tempfile.TemporaryDirectory() as folder:
            top = Path(folder)
            for name in ('port', 'game'):
                (top / name).mkdir()
            (top / 'port/run.sh').write_text(GAME.replace('echo "Runtime: pad replay finished"\n', ''))
            (top / 'game/eboot.bin').write_text('')
            (top / 'route.pad').write_text('0 0 128 128 128 128 0 0\nrace 0\nat 50 1 2 3 0\nat 12400 4 5 6 0\n')
            subprocess.run([sys.executable, str(ROOT / 'tools/fps_bench.py'), '--port', str(top / 'port'), '--game',
                            str(top / 'game'), '--route', str(top / 'route.pad'), '--fps', '30', '--start-delay', '0',
                            '--out', str(top / 'out'), '--timeout', '30'], check=True, capture_output=True, timeout=60)
            self.assertTrue(json.loads((top / 'out/runs.json').read_text())[0]['finished'])


if __name__ == '__main__':
    unittest.main()
