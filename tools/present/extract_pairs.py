# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract non-identifying 2x timing markers from OptiScaler Trace."""
import csv
import datetime
import re
import sys
from pathlib import Path


def extract(root, log):
    with (root / 'drm.csv').open() as f:
        start = int(next(csv.DictReader(f))['sample_ns'])
    shift = int((root / 'offset').read_text())
    date = datetime.datetime.fromtimestamp((start + shift) / 1e9)
    midnight = date.replace(hour=0, minute=0, second=0, microsecond=0)
    origin = int(midnight.timestamp()) * 10**9 - shift
    with (root / 'opti_events.csv').open('x') as f, log.open(errors='replace') as src:
        w = csv.writer(f)
        w.writerow(['time_ns', 'kind', 'id'])
        for line in src:
            if "Passthrough to DLSSG Replacement's EvaluateFeature" in line:
                kind = 'eval'
            elif 'LocalPresent ' in line and line.split('LocalPresent ')[-1].strip().isdigit():
                kind = 'local'
            elif 'hkvkQueuePresentKHR' in line:
                kind = 'end' if 'result:' in line else 'vk'
            else:
                continue
            h, m, s, us = map(int, re.findall(r'\d+', line[:17])[:4])
            t = origin + ((h*60 + m)*60 + s)*10**9 + us*1000
            if start <= t < start + 23000000000:
                w.writerow([t, kind, line.split()[-1] if kind == 'local' else ''])


if __name__ == '__main__':
    extract(Path(sys.argv[1]), Path(sys.argv[2]))
