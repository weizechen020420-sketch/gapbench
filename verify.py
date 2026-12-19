"""Rerun tests and every artifact generator without replacing outputs."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent
CHECKS = (('source_check.py',), ('gapbench.py', '--check'),
          ('field_policy.py', '--check'), ('viewer.py', '--check'))


def main():
    suite = unittest.defaultTestLoader.discover(str(ROOT))
    result = unittest.TextTestRunner().run(suite)
    if result.testsRun < 55 or not result.wasSuccessful() or result.skipped:
        return 1
    for command in CHECKS:
        run = subprocess.run([sys.executable, '-B', *command], cwd=ROOT, timeout=120)
        if run.returncode:
            return run.returncode
    return 0


if __name__ == '__main__':
    sys.exit(main())
