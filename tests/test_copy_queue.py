"""The D3D11 renderer's waiting texture copies (tests/test_copy_queue.cpp)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CXX = os.environ.get('CXX') or shutil.which('c++') or shutil.which('g++') or shutil.which('clang++')


@unittest.skipUnless(CXX and os.name != 'nt', 'needs a C++ compiler')
class CopyQueue(unittest.TestCase):
    def test_cpp(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'test_copy_queue'
            subprocess.run([CXX, '-std=c++20', '-O2', '-UNDEBUG', str(ROOT / 'tests/test_copy_queue.cpp'),
                            '-o', str(out)], check=True, timeout=120)
            subprocess.run([str(out)], check=True, timeout=60)


if __name__ == '__main__':
    unittest.main()
