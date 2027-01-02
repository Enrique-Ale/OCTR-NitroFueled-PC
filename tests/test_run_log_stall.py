"""run.py's pump: a disk that stops for a while does not stop the game, which writes its lines into a pipe."""
import importlib.util
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('run_for_log_stall', ROOT / 'run.py')
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)

LINES = 4000
# 4000 lines of 100 bytes, more than a pipe holds; its exit code is the longest write, in tenths of a second
GAME = f"""
import os, time
longest = 0
for i in range({LINES}):
    start = time.monotonic()
    os.write(1, (str(i).zfill(99) + chr(10)).encode())
    longest = max(longest, time.monotonic() - start)
raise SystemExit(int(longest * 10))
"""


class LogStallTests(unittest.TestCase):
    def test_a_stalled_log_does_not_stop_the_game(self):
        written = []

        def emit(text):
            if not written:
                time.sleep(2)
            written.append(text)

        with mock.patch.object(run, 'emit', emit):
            game = subprocess.Popen([sys.executable, '-c', GAME], stdout=subprocess.PIPE)
            run.pump(game.stdout)
            game.stdout.close()
            self.assertLess(game.wait(), 10, 'the game waited for the log')
        told = [line for line in written if line.startswith('Log: a line took')]
        self.assertEqual(len(told), 1)
        self.assertEqual([int(line) for line in written if line not in told], list(range(LINES)))  # all, in order


if __name__ == '__main__':
    unittest.main()
