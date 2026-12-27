# SPDX-License-Identifier: GPL-3.0-or-later
"""Select the fourth nonempty batch by queue order, never by its duration."""
import bisect
import csv
import gzip
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path
from chain import read, save, calibrated


def select(p, matches=None):
    queue = defaultdict(list)
    meta, acquire = {}, {}
    commands, signals = defaultdict(list), defaultdict(list)
    with gzip.open(p/'graph.csv.gz','rt') as f:
        for row in csv.reader(f):
            kind = row.pop(1)
            if kind not in ('submit','legacy','acquire','cmd','signal'):
                continue
            t,q,b,c,d,e = map(int,row)
            if kind in ('submit','legacy') and b:
                queue[q].append(t)
                meta[q,t]=(b,c,d)
            if kind=='acquire':
                acquire[t]=d
            if kind=='cmd':
                commands[q,t].append(b)
            if kind=='signal':
                signals[q,t].append((b,c))
    stamps = {int(x['batch_ns']):{k:int(v) for k,v in x.items()}
              for x in read(p/'stamp.csv') if int(x['deviation_ns'])<=100000}
    convert=calibrated(list(stamps.values()))
    consumers=defaultdict(list)
    for r in read(p/'dependencies.csv'):
        consumers[int(r['source']),int(r['signal_ns'])].append(r)
    total, capture = Counter(), []
    for r in read(p/'paths.csv'):
        if r['role']!='real':
            continue
        q,copy,final,acq,fp=map(int,(r['queue'],r['copy_submit'],r['final'],r['acquire'],r['present_ns']))
        batches=queue[q]
        win=batches[bisect.bisect_right(batches,copy):bisect.bisect_left(batches,final)]
        if len(win)!=int(r['work']):
            raise ValueError('queue mismatch')
        total['real']+=1
        if matches is not None:
            candidates = [t for t in win if t in matches]
            if len(candidates)!=1:
                total['ambiguous or missing']+=1
                continue
            t=candidates[0]
        elif len(win)<4:
            total['short']+=1
            continue
        else:
            t=win[3]
        total[meta[q,t]]+=1
        if (p/'partial').exists() and meta[q,t]!=(2,0,2):
            continue
        if t not in stamps:
            total['no timestamp']+=1
            continue
        m=stamps[t]
        if tuple(m[k] for k in ('commands','waits','signals'))!=meta[q,t]:
            raise ValueError('stamp mismatch')
        top,end=m['top_tick'],m['bottom_tick']
        links=consumers[q,t]
        later=[x for x in links if x['kind']=='binary' and int(x['queue'])==q]
        following=win.index(t)+1
        t5=win[following] if len(win)>following else 0
        next_wait=any(int(x['wait_ns'])==t5 for x in later)
        if not acquire[acq]:
            raise ValueError('missing acquire entry')
        capture.append(dict(batch_ns=t,queue=q,cmds=' '.join(map(str,commands[q,t])),waits=m['waits'],signals=m['signals'],
            returned_ns=m['returned_ns'],work=len(win),fifth_ns=t5,waited_by_fifth=int(next_wait),acquire_ns=acquire[acq],
            acquired_ns=acq,final_ns=final,present_ns=fp,mid=r['mid'],image=r['image'],src=r['src'],
            duration_ms=(end-top)/1e5,submit_to_acquire_ms=(acquire[acq]-m['submit_ns'])/1e6,
            end_after_acquire_ms=(convert(m,end)-acq)/1e6,
            end_to_final_top_us=(stamps[final]['top_tick']-end)/100))
        if matches is not None:
            capture[-1]['position']=following
            capture[-1]['next_ns']=capture[-1].pop('fifth_ns')
            capture[-1]['waited_by_next']=capture[-1].pop('waited_by_fifth')
    if matches is not None:
        if not capture:
            raise ValueError('no matching heavy batches')
        print(total)
        save(p/'heavy.csv',capture)
        return capture
    print(p,total,len(capture))
    if capture:
        for key in list(capture[0])[-4:]:
            a=sorted(x[key] for x in capture)
            print(key,*(round(a[int(f*len(a))],4) for f in (.05,.5,.95)))
        print('submitted before acquire',sum(x['submit_to_acquire_ms']>0 for x in capture),
              'fifth waits',sum(x['waited_by_fifth'] for x in capture))
        save(p/'fourth.csv',capture)
    return capture


if __name__=='__main__':
    for root in sys.argv[1:]:
        select(Path(root))
