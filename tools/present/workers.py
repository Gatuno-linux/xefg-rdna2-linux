# SPDX-License-Identifier: GPL-3.0-or-later
"""Sample only Streamline workers of the isolated child through Linux procfs."""
import csv
from pathlib import Path
import sys
import time


def sample(game, seconds, output):
    matches=[]
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if (proc/'comm').read_text().strip()=='ffxvi.exe' and (proc/'cwd').resolve()==game.resolve():
                matches.append(proc)
        except OSError:
            continue
    proc,=matches
    tasks=[]
    for t in (proc/'task').iterdir():
        try:
            if (t/'comm').read_text().startswith('nv.sl.dlss_g'):
                tid=int(next(x for x in (t/'status').read_text().splitlines() if x.startswith('NSpid:')).split()[-1])
                tasks.append((tid,(t/'schedstat').open(),(t/'wchan').open()))
        except OSError:
            continue
    if not tasks:
        raise ValueError('no DLSS-G workers')
    with output.open('x') as f:
        w=csv.writer(f)
        w.writerow('ns worker cpu_ns ready_ns slices state'.split())
        stop=time.monotonic_ns()+int(seconds*1e9)
        while time.monotonic_ns()<stop:
            for i,stats,wait in tasks:
                stats.seek(0)
                wait.seek(0)
                cpu,ready,n=stats.read().split()
                status=wait.read().strip()
                w.writerow((time.monotonic_ns(),i,cpu,ready,n,status))
            time.sleep(.0004)


if __name__=='__main__':
    sample(Path(sys.argv[1]),float(sys.argv[2]),Path(sys.argv[3]))
