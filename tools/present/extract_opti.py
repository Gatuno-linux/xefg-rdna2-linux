# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract only LocalPresent metrics. Run on the test machine in its local time zone."""
import csv
import datetime
import re
import sys
from pathlib import Path

def extract(root, log):
    offset = int((root/'offset').read_text())
    with (root/'drm.csv').open() as f:
        start = int(next(csv.DictReader(f))['sample_ns'])
    stamp = datetime.datetime.fromtimestamp((start+offset)/1e9)
    midnight = int(stamp.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())*10**9-offset
    pattern = re.compile(r'\[(\d+):(\d+):(\d+)\.(\d{6})\].*LocalPresent SyncInterval: (\d+), Flags: (\w+), Frametime: ([.\d]+)')
    with log.open(errors='replace') as src, (root/'opti.csv').open('x') as out:
        writer = csv.writer(out)
        writer.writerow(['time_ns','sync_interval','flags_raw','frametime_ms'])
        for line in src:
            match = pattern.match(line)
            if not match:
                continue
            h,minute,s,us = map(int,match.groups()[:4])
            t = midnight + ((h*60+minute)*60+s)*10**9+us*1000
            if t < start-43200*10**9:
                t += 86400*10**9
            if start <= t < start + 23*10**9:
                writer.writerow((t,*match.groups()[4:]))

if __name__ == '__main__':
    extract(Path(sys.argv[1]),Path(sys.argv[2]))
