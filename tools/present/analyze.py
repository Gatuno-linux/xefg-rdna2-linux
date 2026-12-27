# SPDX-License-Identifier: GPL-3.0-or-later
"""Analyze the middle 20 s of a 23 s trace. No inference of displayed FPS."""
import csv
import statistics as stats
import sys
from collections import Counter
from pathlib import Path

def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))

def analyze(root):
    drm = rows(root/'drm.csv')
    x = rows(root/'x.csv') if (root/'x.csv').exists() else None
    files = list(root.glob('wsi-*.csv'))
    if len(files) != 1:
        raise ValueError('Select one process trace')
    vk = rows(files[0])
    start = int(drm[0]['sample_ns']) + 1_500_000_000
    stop = start + 20_000_000_000
    if int(drm[-1]['sample_ns']) < stop:
        raise ValueError('Incomplete KMS trace')
    def window(data, field, factor=1):
        return [r for r in data if start <= int(r[field])*factor < stop]
    d = window(drm, 'vblank_ns')
    p = window([r for r in vk if r['event']=='present'], 'start_ns')
    a = window(x, 'ust_us', 1000) if x is not None else None
    if len(p)<2 or a == [] or len(d)<3:
        raise ValueError('Missing event stream')
    if len(set(r['swapchain'] for r in p)) != 1 or (a and len(set(r['window'] for r in a)) != 1):
        raise ValueError('Multiple streams')
    def intervals(data, field, divisor):
        t = [int(r[field]) for r in data]
        return [(b-a)/divisor for a,b in zip(t,t[1:])]
    def report(name, dt):
        if not dt or min(dt)<0 or max(dt)==0:
            raise ValueError('Invalid timestamps')
        t = sorted(dt)
        corr = stats.correlation(dt[:-1],dt[1:]) if len(dt)>2 and stats.pstdev(dt[:-1]) and stats.pstdev(dt[1:]) else None
        print(name, len(dt) if name == 'base' else len(dt)+1, round(1000/stats.mean(t),2),
              *(round(t[int(len(t)*p)],3) for p in (.05,.5,.95,.99)),
              round(max(t),3),round(100*sum(v<2 for v in t)/len(t),2),round(stats.pstdev(dt),3),round(corr,3) if corr is not None else '-')
    print(root, start, stop)
    print('stage count Hz P05 P50 P95 P99 max_ms pct_under_2ms std_ms lag1')
    if (root/'opti.csv').is_file():
        report('OptiScaler',intervals(window(rows(root/'opti.csv'),'time_ns'),'time_ns',1e6))
    report('WSI',intervals(p,'start_ns',1e6))
    markers = {int(r['start_ns']):r for r in vk if r['event']=='ready'}
    if markers:
        ready = [markers.get(int(r['start_ns'])) for r in p]
        if any(not m or m['result']!='0' or m['detail']!=r['detail'] or
               m['swapchain']!=r['swapchain'] for r,m in zip(p,ready)):
            raise ValueError('Incomplete or mismatched fence data')
        report('Fence',intervals(ready,'end_ns',1e6))
        delay = [(int(m['end_ns'])-int(m['start_ns']))/1e6 for m in ready]
        print('Fence delay ms P05 P50 P95 P99 max',
              *(round(sorted(delay)[int(x*len(delay))],3) for x in (.05,.5,.95,.99)),round(max(delay),3))
        print('Fence delay alternating medians ms',*(round(stats.median(delay[i::2]),3) for i in (0,1)))
        print('Fence alternating medians ms',*(round(stats.median(intervals(ready,'end_ns',1e6)[i::2]),3) for i in (0,1)))
    if a: report('X11',intervals(a,'ust_us',1000))
    kms = intervals(d,'vblank_ns',1e6)
    report('KMS',kms)
    mean = stats.mean(kms)
    crosses = [(a < mean) != (b < mean) for a,b in zip(kms,kms[1:])]
    print('KMS mean crossings pct',round(100*stats.mean(crosses),2))
    print('KMS over 12 ms pct',round(100*stats.mean(t>12 for t in kms),2))
    for lag in (2,3,4):
        if len(kms)>lag+1 and stats.pstdev(kms[:-lag]) and stats.pstdev(kms[lag:]):
            print('KMS lag',lag,round(stats.correlation(kms[:-lag],kms[lag:]),3))
    print('KMS adjacent pair std ms',round(stats.pstdev(a+b for a,b in zip(kms,kms[1:])),3))
    print('KMS alternating medians ms',*(round(stats.median(kms[i::2]),3) for i in (0,1)))
    if (root/'base.csv').is_file():
        base = rows(root/'base.csv')
        dt = [float(r['dt_ms']) for r in base]
        report('base',dt)
        print('gen_frames',Counter(r['gen_frames'] for r in base))
    print('present results',Counter(r['result'] for r in p),
          'X modes',Counter(r['mode'] for r in a) if a else 'N/A',
          'VRR',Counter(r['vrr_enabled'] for r in d),
          'seq gaps',int(d[-1]['seq'])-int(d[0]['seq'])+1-len(d))
    print('swap modes',[r['detail'] for r in vk if r['event']=='swap' and int(r['start_ns'])<stop])
    print('present median us',stats.median(int(r['end_ns'])-int(r['start_ns']) for r in p)/1000)
    return start,stop

if __name__=='__main__':
    for folder in sys.argv[1:]:
        analyze(Path(folder))
