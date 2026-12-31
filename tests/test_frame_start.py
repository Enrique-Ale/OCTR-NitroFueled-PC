"""The frame limit's slots and the low latency hold before them (simulated game, tests/test_frame_start.cpp)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CXX = os.environ.get('CXX') or shutil.which('c++') or shutil.which('g++') or shutil.which('clang++')


@unittest.skipUnless(CXX and os.name != 'nt', 'needs a C++ compiler')
class FrameStart(unittest.TestCase):
    def test_cpp(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ('test_flip_timing', 'test_frame_start'):
                with self.subTest(name):
                    out = Path(folder) / name
                    subprocess.run([CXX, '-std=c++20', '-O2', '-UNDEBUG', '-pthread', '-I' + str(ROOT),
                                    str(ROOT / f'tests/{name}.cpp'), '-o', str(out)], check=True, timeout=120)
                    subprocess.run([str(out)], check=True, timeout=60)


if __name__ == '__main__':
    unittest.main()
