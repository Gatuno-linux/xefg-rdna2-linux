# SPDX-License-Identifier: GPL-3.0-or-later
"""RX 6950 XT RADV only. Device ticks at 10 ns, 64 valid bits, queue family 0."""
import bisect
import csv
import statistics as st
import sys
from pathlib import Path

def read(p):
    with p.open() as f:
        return list(csv.DictReader(f))

def analyze(p):
    start = int(read(p/'drm.csv')[0]['sample_ns']) + 1500000000
    stop = start + 20000000000
    vk = [int(x['start_ns']) for x in read(next(p.glob('wsi-*.csv')))
          if x['event']=='present' and x['result']=='0']
    markers = read(p/'opti_events.csv')
    def times(k):
        return [int(x['time_ns']) for x in markers if x['kind']==k]
    local, calls, ends, evals = map(times, ('local','vk','end','eval'))
    ids = [int(x['id']) for x in markers if x['kind']=='local']
    # Accept only unambiguous, nested LocalPresent -> Wine hook -> Vulkan chains.
    mapping = {}
    for i,(a,b) in enumerate(zip(local,local[1:])):
        j = bisect.bisect_left(calls,a)
        h = bisect.bisect_left(ends,a)
        u = bisect.bisect_left(vk,a)
        if (j<len(calls) and h<len(ends) and u<len(vk) and ids[i+1]==ids[i]+1
                and a<=calls[j]<=vk[u]<=ends[h]<b
                and bisect.bisect_left(vk,b)==u+1 and bisect.bisect_left(calls,b)==j+1):
            mapping[i]=vk[u]
    labels = {}
    for number,(a,b) in enumerate(zip(evals,evals[1:])):
        i = bisect.bisect_left(local,a)
        if bisect.bisect_left(local,b)!=i+2 or i not in mapping or i+1 not in mapping:
            continue
        if start<=mapping[i] and mapping[i+1]<stop:
            labels[mapping[i]]=(number,ids[i],'generated_est')
            labels[mapping[i+1]]=(number,ids[i+1],'real_est')
    src = read(p/'stamp.csv')
    rows = {int(r['present_ns']):{k:int(v) for k,v in r.items()} for r in src if int(r['present_ns'])}
    if len(rows)!=sum(int(r['present_ns'])!=0 for r in src):
        raise ValueError('duplicate producer')
    window = [t for t in vk if start<=t<stop]
    if not all(t in rows for t in window):
        raise ValueError('Missing producer')
    bad={labels[t][0] for t in labels if rows[t]['deviation_ns']>100000}
    labels={t:v for t,v in labels.items() if v[0] not in bad}
    if not window or len(labels)<.95*len(window):
        raise ValueError(f'Insufficient coverage {len(labels)}/{len(window)}')
    stages={(rows[t].get('wait_stage'),rows[t].get('signal_stage')) for t in window}
    print('Stage masks',stages)
    results=[]
    last=None
    for t in window:
        r=rows[t]
        if (r['family']!=0 or r['signals']!=1 or r['api']!=2 or r['commands']!=1
                or r['waits']!=1 or r['submit_ns']>r['returned_ns'] or r['returned_ns']>t
                or r['bottom_tick']<r['top_tick'] ):
            raise ValueError('unexpected producer or calibration')
        def mono(k):
            return r['mono_ns']+(r[k]-r['device_tick'])*10
        top,bot=mono('top_tick'),mono('bottom_tick')
        if top<r['submit_ns']-r['deviation_ns'] or bot>r['mono_ns'] or (last and bot<=last):
            raise ValueError('timestamp order')
        if t in labels:
            pair,idx,kind=labels[t]
            results.append(dict(pair=pair,local=idx,kind=kind,present_ns=t,sem=r['sem'],
                before_top_ms=(top-r['submit_ns'])/1e6,span_us=(bot-top)/1e3,
                end_minus_present_ms=(bot-t)/1e6,end_interval_ms=(bot-last)/1e6 if last else None))
        last=bot if r['deviation_ns']<=100000 else None
    print(p,len(window),'matched',len(results),'excluded',len(window)-len(results),
          'max deviation ns',max(rows[t]['deviation_ns'] for t in labels))
    with (p/'classified.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=results[0].keys())
        w.writeheader()
        w.writerows(results)
    for k in ['generated_est','real_est']:
        print(k,'P05 P50 P95')
        for name in list(results[0])[-4:]:
            vals=sorted(x[name] for x in results if x['kind']==k and x[name] is not None)
            print(name,*(round(vals[int(p*len(vals))],4) for p in (.05,.5,.95)))
    diff=[b['end_minus_present_ms']-a['end_minus_present_ms'] for a,b in zip(results[::2],results[1::2])]
    print('paired difference median ms',round(st.median(diff),4),'positive',sum(x>0 for x in diff),'of',len(diff))

if __name__=='__main__':
    for folder in sys.argv[1:]:
        analyze(Path(folder))
