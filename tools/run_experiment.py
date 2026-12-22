#!/usr/bin/env python3
"""Run an experiment with the project root as cwd and imports preserved."""
import argparse
import os
from pathlib import Path
import runpy
import sys
ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('script', help='Filename in experiments/, e.g. test_WTL.py')
p.add_argument('args', nargs=argparse.REMAINDER)
a = p.parse_args()
script = (ROOT / 'experiments' / a.script).resolve()
if script.parent != ROOT / 'experiments' or not script.is_file():
    p.error('Choose an existing .py file directly inside experiments/')
os.chdir(ROOT)
sys.path[:0] = [str(script.parent), str(ROOT)]
sys.argv = [str(script), *a.args]
runpy.run_path(str(script), run_name='__main__')
