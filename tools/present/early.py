# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure present scheduling from QPC durations anchored at Vulkan present."""
import csv
import gzip
import statistics
import sys
from collections import Counter
from pathlib import Path
from chain import read, save, analyze as reconstruct
import bisect


def analyze(p):
    events=read(p/'worker.csv')
    presents=[r for r in read(p/'wsi-1.csv') if r['event']=='present']
    reconstruct(p, schedule_only=True)
    roles=read(p/'roles.csv')
    shift=statistics.median(int(x['eval_ns'])-100*int(x['qpc']) for x in roles)
    calls=[int(e['call'])+shift for e in events]
    opt=[int(x['time_ns']) for x in read(p/'opti.csv')]
    if calls!=sorted(calls) or opt!=sorted(opt):
        raise ValueError('clock order')
    table={int(r['start_ns']):r for r in presents}
    used=set()
    stamps={int(x['batch_ns']):int(x['returned_ns']) for x in read(p/'stamp.csv')}
    acquire={}
    with gzip.open(p/'graph.csv.gz','rt') as f:
        for t,op,a,b,c,d,e in csv.reader(f):
            if op=='acquire':
                acquire[int(t)]=int(d)
    rows=[]
    for path in read(p/'paths.csv'):
        t=int(path['present_ns'])
        i=bisect.bisect_left(calls,t-1500000)
        if i>=len(events) or abs(calls[i]-t)>1500000 or i in used or (i+1<len(calls) and calls[i+1]<=t+1500000):
            raise ValueError('unmatched worker')
        used.add(i)
        x=events[i]
        if x['slot']!=table[t]['detail']:
            raise ValueError('slot mismatch')
        j=bisect.bisect_right(opt,t)-1
        if j<0 or t-opt[j]>2000000:
            raise ValueError('unmatched local present')
        entry,enqueue,callback,attempt,call=[int(x[k]) for k in ('entry','enqueue','callback','attempt','call')]
        if not entry<=enqueue<=callback<=attempt<=call:
            raise ValueError('event order')
        acq=int(path['acquire'])
        start=acquire[acq]
        copy=stamps[int(path['copy_submit'])]
        rows.append(dict(present_ns=t,role=path['role'],slot=path['slot'],
            copy_to_entry_us=(t-(call-entry)-copy)/1000,
            entry_us=(enqueue-entry)/1000,queue_us=(callback-enqueue)/1000,
            callback_us=(attempt-callback)/1000,attempt_to_present_us=(call-attempt)/1000,
            acquire_us=(acq-start)/1000,acquire_before_copy=int(acq<copy),
            acquire_lead_us=(t-acq)/1000,copy_to_present_us=(t-copy)/1000,
            opti_to_present_us=(t-opt[j])/1000,copy_to_opti_us=(opt[j]-copy)/1000,
            previous_probe=x['previous_probe']))
    save(p/'schedule.csv',rows)
    for role in ('real','generated'):
        sub=[r for r in rows if r['role']==role]
        print(p,role,len(sub),Counter(r['previous_probe'] for r in sub))
        for key in list(rows[0])[3:-1]:
            a=sorted(r[key] for r in sub)
            print(key,*(round(a[int(len(a)*q)],3) for q in (.05,.5,.95)))
        print('before copy',sum(r['acquire_before_copy'] for r in sub))


if __name__=='__main__':
    for arg in sys.argv[1:]:
        analyze(Path(arg))
