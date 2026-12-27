# SPDX-License-Identifier: GPL-3.0-or-later
"""Linux RADV lab. Match copies to WSI images through submitted command buffers."""
import bisect
import csv
import gzip
import sys
from collections import Counter, defaultdict
from pathlib import Path
from chain import read, save, calibrated


def analyze(p):
    start=int(read(p/'drm.csv')[0]['sample_ns'])+1500000000
    stop=start+20000000000
    expected={int(r['start_ns']) for r in read(p/'wsi-1.csv')
              if r['event']=='present' and start<=int(r['start_ns'])<stop}
    local={int(x['call']):int(x['start']) for x in read(p/'local.csv')}
    calls=sorted(local)
    samples=defaultdict(list)
    for x in read(p/'workers.csv'):
        samples[int(x['worker'])].append((int(x['ns']),x['state']))
    stamps={int(x['batch_ns']):{k:int(v) for k,v in x.items()} for x in read(p/'stamp.csv')}
    convert=calibrated(list(stamps.values()))
    returned={t:x['returned_ns'] for t,x in stamps.items()}
    roles=read(p/'roles.csv')
    times=[int(r['eval_ns']) for r in roles]
    second=defaultdict(list)
    for prev,r in zip(roles,roles[1:]):
        if int(r['real'])==0 and int(prev['real']) and r['input']==prev['input']:
            second[int(r['gen'])].append((int(r['eval_ns']),int(prev['eval_ns'])))
    cmds=defaultdict(list)
    tags,worker,images,copies,blits,signals={},{},{},{},{},{}
    rows=[]
    with gzip.open(p/'graph.csv.gz','rt') as f:
        for t,k,*v in csv.reader(f):
            t=int(t)
            a,b,c,d,e=map(int,v)
            if k=='begin':
                cmds[a].clear()
                worker.pop(a,None)
            elif k=='swapimg':
                images[a,b]=c
            elif k=='recorder':
                worker[a]=(b,c)
            elif k in ('blit','copy') and (d,e)==(2560,1440):
                cmds[a].append((t,k,b,c,worker.get(a,(0,0))))
            elif k=='cmd':
                for ct,op,src,dst,w in cmds[b]:
                    if op=='blit':
                        blits[t]=(src,dst)
                        continue
                    j=bisect.bisect_right(times,ct)-1
                    if j>=0:
                        r=roles[j]
                        if (src,dst)==(int(r['input']),int(r['real'])) and ct-times[j]<3000000:
                            tags[int(r['gen'])]=('generated',times[j])
                            tags[dst]=('real',times[j])
                    tag=tags.get(src,('unknown',0))
                    if src in second:
                        ix=bisect.bisect_right(second[src],(ct,ct))-1
                        if ix>=0 and ct-second[src][ix][0]<40000000:
                            tag=('generated2',second[src][ix][1])
                    copies[dst]=(t,ct,w,tag,src)
            elif k=='signal' and c==0:
                signals[b]=t
            elif k=='present' and t in expected:
                final=signals.pop(b)
                mid,out=blits[final]
                if images[c,d]!=out:
                    raise ValueError('wrong swapchain image')
                sub,ct,(tid,sl),(role,ev),source=copies[mid]
                if not (ct<=sub<final<t and t-ct<50000000):
                    raise ValueError('copy outside frame')
                j=bisect.bisect_right(calls,t)-1
                if j<0 or t-calls[j]>3000000:
                    raise ValueError('no nearby LocalPresent')
                call=calls[j]
                enter=local[call]
                a0=returned[sub]
                s=samples[tid]
                left=bisect.bisect_left(s,(a0,))
                right=bisect.bisect_left(s,(enter,))
                states=Counter(x[1] for x in s[left:right])
                m=stamps[final]
                if m['present_ns']!=t:
                    raise ValueError('timestamp mismatch')
                after=(convert(m,m['bottom_tick'])-t)/1e6 if m['deviation_ns']<=100000 else None
                rows.append(dict(gpu_after_ms=after,present=t,role=role,eval_ns=ev,source=source,worker=tid,
                    streamline=sl,copy_ns=sub,record_to_local_ms=(enter-ct)/1e6,
                    return_to_local_ms=(enter-a0)/1e6,local_us=(call-enter)/1e3,
                    downstream_us=(t-call)/1e3,observations=sum(states.values()),
                    no_wait_channel=states['0'],futex=states['futex_wait'],
                    select_wait=states['do_select'],ntsync=states['ntsync_schedule']))
    if len(rows)!=len(expected) or len({r['copy_ns'] for r in rows})!=len(rows):
        raise ValueError('incomplete or repeated copy')
    groups=defaultdict(list)
    for r in rows:
        groups[r['eval_ns']].append(r['role'])
    order=['generated','generated2','real'] if second else ['generated','real']
    for n,(ev,seq) in enumerate(groups.items()):
        if ev==0 or not (seq==order or (n==0 and seq==order[-len(seq):]) or
                           (n==len(groups)-1 and seq==order[:len(seq)])):
            raise ValueError(f'invalid role sequence {seq}')
    print('complete groups',sum(seq==order for seq in groups.values()))
    save(p/'prelocal.csv',rows)
    for role in sorted({r['role'] for r in rows}):
        part=[r for r in rows if r['role']==role]
        print(p,role,len(part),Counter((r['worker'],r['streamline']) for r in part))
        for k in ('return_to_local_ms','local_us','downstream_us'):
            a=sorted(x[k] for x in part)
            print(k,*(round(a[int(len(a)*q)],3) for q in (.05,.5,.95)))
        print('samples/no-wchan/futex/select/ntsync',*[sum(x[k] for x in part) for k in ('observations','no_wait_channel','futex','select_wait','ntsync')])
    for i,s in samples.items():
        print('worker',i,Counter(x[1] for x in s).most_common(4))


if __name__=='__main__':
    for arg in sys.argv[1:]:
        analyze(Path(arg))
