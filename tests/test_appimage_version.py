"""packaging/appimage.sh accepts a build of the current sources, tagged or not, and no other."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAST_CHECK = 7   # The stand-in for $PYTHON, which the script runs right after the version check.


@unittest.skipUnless(sys.platform.startswith('linux'), 'the AppImage is packaged on Linux')
class AppImageVersion(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'repo'
        for name in ('packaging/appimage.sh', 'tools/build_version.py', 'build.sh', 'gpu/CMakeLists.txt'):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, target)
        (self.root / '.gitignore').write_text('out/\n__pycache__/\n')
        for name in ('launcher/sacredfire-launcher', 'sacredfire', 'gpu/libbbgpu.so'):
            target = self.root / 'out' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'')
        python = Path(folder.name) / 'python'
        python.write_text(f'#!/bin/sh\nexit {PAST_CHECK}\n')
        python.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ('BB_ALLOW_DIRTY', 'BB_VERSION')}
        self.env['PYTHON'] = str(python)
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false',
                 'commit', '-qm', 'test')

    def git(self, *args):
        subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True)

    def build(self):
        version = subprocess.check_output([sys.executable, 'tools/build_version.py'], cwd=self.root, env=self.env)
        (self.root / 'out/VERSION').write_bytes(version)
        return version.decode().strip()

    def package(self):
        return subprocess.run(['bash', 'packaging/appimage.sh'], cwd=self.root, env=self.env,
                              capture_output=True, text=True)

    def test_untagged_commit(self):
        self.assertTrue(self.build().startswith('dev-'))
        self.assertEqual(self.package().returncode, PAST_CHECK)

    def test_tagged_commit(self):
        self.git('tag', 'v1.2.3')
        self.assertEqual(self.build(), 'v1.2.3')
        self.assertEqual(self.package().returncode, PAST_CHECK)

    def test_another_build_or_edited_sources(self):
        self.build()
        (self.root / 'out/VERSION').write_text('dev-0\n')
        result = self.package()
        self.assertEqual(result.returncode, 1)
        self.assertIn('run build.sh again', result.stderr)
        with (self.root / 'build.sh').open('a') as script:
            script.write('# edited\n')
        self.build()
        result = self.package()
        self.assertEqual(result.returncode, 1)
        self.assertIn('uncommitted changes', result.stderr)


if __name__ == '__main__':
    unittest.main()
