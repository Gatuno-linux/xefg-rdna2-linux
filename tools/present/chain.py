# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconstruct FFXVI 2x roles from submitted copy commands, not presentation order."""
import bisect
import csv
import gzip
import statistics as st
import sys
from pathlib import Path
from collections import Counter, defaultdict


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def save(path, rows):
    with path.open('w') as f:
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows(rows)


def calibrated(rows):
    # Estimate device period from nearby calibration pairs (clock slew).
    pairs = sorted((x['device_tick'],x['mono_ns']) for x in rows if x['deviation_ns']<=100000)
    def convert(r, tick):
        dev = r['device_tick']
        i = bisect.bisect_left(pairs,(dev-50000000,))
        j = min(len(pairs)-1,bisect.bisect_left(pairs,(dev+50000000,)))
        a,b = pairs[i]
        c,d = pairs[j]
        period = (d-b)/(c-a)
        if not 9.99 < period < 10.01:
            raise ValueError('unexpected timestamp period')
        return round(r['mono_ns']+(tick-dev)*period)
    return convert


def analyze(p, schedule_only=False):
    anchor = p/'window_ns'
    start = (int(anchor.read_text()) if anchor.exists() else
             int(read(p/'drm.csv')[0]['sample_ns'])) + 1500000000
    stop = start + 20000000000
    roles = [tuple(map(int, r.values())) for r in read(p/'roles.csv')]
    times = [r[0] for r in roles]
    # Wine QPC can drift relative to CLOCK_MONOTONIC during clock slewing.
    delta = [q*100-t for t,q,*_ in roles]
    span = times[-1]-times[0]
    rate = (delta[-1]-delta[0])/span if span else 0
    skew = st.median(d-rate*(t-times[0]) for d,t in zip(delta,times))
    if abs(rate)>0.0005 or times!=sorted(times) or any(abs(q*100-t-skew-rate*(t-times[0]))>1000000 or len({g,r,b,0})!=4 for t,q,g,r,b in roles):
        raise ValueError('role clock or alias')
    # Key by command buffer generation. Never infer execution from recording time.
    rec = defaultdict(list)
    families, types, images, acquired = {}, {}, {}, {}
    submitted, meta, blits, copies = {}, {}, {}, {}
    signals, binary, batches, counts = {}, {}, defaultdict(list), Counter()
    edges = Counter()
    ticks, marks, dependencies = {}, {}, []
    rows = [{a:int(b) for a,b in r.items()} for r in read(p/'stamp.csv')]
    convert = calibrated(rows)
    for r in rows:
        t = r['batch_ns']
        if not t or r['deviation_ns']>100000:
            continue
        top, end = [convert(r,r[x])
                    for x in ('top_tick','bottom_tick')]
        if top < r['submit_ns']-r['deviation_ns'] or top>end or end>r['mono_ns']:
            raise ValueError('invalid GPU timestamp')
        ticks[t] = (r['top_tick'],r['bottom_tick'])
        marks[t] = (r['submit_ns'],top,end,r['present_ns'])
    expected = {int(r['start_ns']):(int(r['swapchain']),int(r['detail']))
                for r in read(next(p.glob('wsi-*.csv')))
                if r['event']=='present' and start<=int(r['start_ns'])<stop}
    paths = []
    fails = Counter()
    current = None
    link_for_wait = {}
    with gzip.open(p/'graph.csv.gz','rt') as f:
        for row in csv.reader(f):
            kind = row.pop(1)
            t,a,b,c,d,e = map(int,row)
            inside = start<=t<stop
            if kind=='queue':
                families[a]=b
            elif kind=='sem':
                types[a]=b
                binary.pop(a,None)
            elif kind=='swapimg':
                images[a,b]=c
            elif kind=='begin':
                rec[a]=[]
            elif kind in ('copy','blit'):
                if (d,e)==(2560,1440):
                    rec[a].append((t,kind,b,c))
            elif kind=='seed':
                binary[b]=(a,t)
            elif kind=='acquire':
                acquired[a]=(t,b,c)
                binary[a]=(0,t)
            elif kind in ('submit','legacy'):
                batches[a].append(t)
                meta[a,t]=(a,b,c,d)
                submitted[a,t]=[[],[],[]]
                if inside:
                    counts[a,'batches']+=1
                    counts[a,'empty']+=int(b==0)
            elif kind=='cmd':
                submitted[a,t][0].append(b)
                for ct,op,src,dst in rec[b]:
                    if op=='blit':
                        blits[t]=(src,dst,b)
                        continue
                    # Verify Backbuffer -> OutputReal in this exact NGX evaluation.
                    j=bisect.bisect_right(times,ct)-1
                    if j>=0:
                        ev,qpc,g,r,back=roles[j]
                        if (src,dst)==(back,r) and 0<=ct-ev<3000000:
                            current=(ev,g,r,back,t,b,ct,a)
                    if current and src in current[1:3]:
                        copies[dst]=(current,src,t,b,ct,a)
                    else:
                        copies.pop(dst,None)
            elif kind in ('signal','host'):
                if kind=='signal':
                    submitted[a,t][2].append((b,c))
                if types.get(b,0):
                    signals[b,c]=(a,t)
                else:
                    binary[b]=(a,t)
                if inside:
                    counts[a,'timeline_sig' if types.get(b) else 'binary_sig']+=1
            elif kind=='wait':
                submitted[a,t][1].append((b,c,d,acquired.get(b)))
                if inside:
                    src,source=binary.pop(b,(-1,0)) if not types.get(b) else (-1,0)
                    link='binary'
                    if types.get(b):
                        src,source=signals.get((b,c),(-1,0))
                        link='timeline'
                    elif source and acquired.get(b,(0,))[0]==source:
                        link='acquire'
                        link_for_wait[t]=source
                        src=0
                    dependencies.append(dict(wait_ns=t,queue=a,sem=b,value=c,stage=d,
                                             kind=link,source=src,signal_ns=source))
                    counts[a,'timeline_wait' if types.get(b) else 'binary_wait']+=1
                    if types.get(b):
                        edges[a,b,c]+=1
            elif kind=='present' and inside:
                if expected.get(t)!=(c,d):
                    raise ValueError('WSI identity')
                signal_queue,final=binary.pop(b,(-1,0))
                dependencies.append(dict(wait_ns=t,queue=a,sem=b,value=0,stage=0,
                                         kind='present',source=signal_queue,signal_ns=final))
                if final not in blits:
                    fails['no blit']+=1
                    continue
                mid,out,blit_cmd=blits[final]
                if mid not in copies or images[c,d]!=out:
                    fails['unlinked image']+=1
                    continue
                role,src,copy,copy_cmd,recorded,cq=copies[mid]
                ev,g,r,back,producer,eval_cmd,origin,eq=role
                cmd,wait,sig=submitted[a,final]
                if not (len(cmd)==1 and len(wait)==1 and sig==[(b,0)] and wait[0][3]
                        and link_for_wait.get(final)==wait[0][3][0]
                        and wait[0][3][1:]==(c,d) and wait[0][3][0]<final
                        and cq==signal_queue==a
                        and ev<=origin<=producer<copy<final<t
                        and producer<recorded<=copy and t-ev<60000000):
                    fails['chain']+=1
                    continue
                if final not in marks or copy not in marks:
                    fails['calibration']+=1
                    continue
                submit,top,end,pt=marks[final]
                if pt!=t:
                    raise ValueError('producer present mismatch')
                since=batches[a]
                window=since[bisect.bisect_right(since,copy):bisect.bisect_left(since,final)]
                work=[x for x in window if meta[a,x][1]]
                last=work[-1] if work else copy
                if last not in marks:
                    fails['previous timestamp']+=1
                    continue
                paths.append(dict(eval_ns=ev,role='real' if src==r else 'generated',
                    src=src,back=back,mid=mid,image=out,slot=d,queue=a,eval_queue=eq,
                    eval_cmd=eval_cmd,copy_cmd=copy_cmd,blit_cmd=blit_cmd,
                    eval_submit=producer,copy_submit=copy,acquire=wait[0][3][0],
                    acquire_sem=wait[0][0],last_work=last,final=final,present_sem=b,present_ns=t,
                    work=len(work),empty=len(window)-len(work),copy_to_top_ms=(ticks[final][0]-ticks[copy][1])/1e5,
                    last_to_top_us=(ticks[final][0]-ticks[last][1])/100,
                    last_after_submit_ms=(marks[last][2]-submit)/1e6,
                    pre_ms=(top-submit)/1e6,span_us=(end-top)/1e3,after_ms=(end-t)/1e6))
    for dep in dependencies:
        if dep['kind']=='timeline':
            dep['source'],dep['signal_ns']=signals.get((dep['sem'],dep['value']),(-1,0))
    print('links',Counter((v['kind'],v['source'],v['queue']) for v in dependencies))
    if any(tuple(map(len,submitted[a,t]))!=m[1:] for (a,t),m in meta.items() if start<=t<stop):
        raise ValueError('incomplete batch')
    if len({x['copy_submit'] for x in paths})!=len(paths):
        raise ValueError('duplicate output copy')
    omitted=fails['calibration'] if schedule_only else 0
    if len(paths)+omitted!=len(expected) or len(set(x['present_ns'] for x in paths))!=len(paths):
        raise ValueError(f'broken lineage: {fails}')
    if any(dep['source']==-1 and (not schedule_only or dep['kind']!='timeline') for dep in dependencies):
        raise ValueError('unresolved semaphore')
    save(p/'dependencies.csv',dependencies)
    save(p/'all_paths.csv',paths)
    pairs=defaultdict(list)
    for x in paths:
        pairs[x['eval_ns']].append(x)
    good=[v for v in pairs.values() if len(v)==2 and {x['role'] for x in v}=={'real','generated'}]
    print(p,len(expected),len(paths),fails,len(good),Counter(v[0]['role'] for v in good))
    for role in ('generated','real'):
        part=[x for v in good for x in v if x['role']==role]
        print(role,Counter((x['queue'],x['eval_queue']) for x in part).most_common(3))
        for key in list(paths[0])[-8:]:
            z=sorted(x[key] for x in part)
            print(key,*(round(z[int(len(z)*a)],4) for a in (.05,.5,.95)))
    print('families',[(q,families.get(q),counts[q,'batches']) for q in batches if counts[q,'batches']])
    print('timeline',Counter((signals.get((s,v),(-1,))[0],q) for (q,s,v),c in edges.items() for _ in range(c)))
    if not good or len(good)*2 < len(expected)*.99:
        raise ValueError('insufficient complete pairs')
    save(p/'paths.csv',[x for v in good for x in v])
    save(p/'queues.csv',[dict(queue=q,family=families[q],**{k:v for (a,k),v in counts.items() if a==q}) for q in batches if counts[q,'batches']])


if __name__=='__main__':
    for folder in sys.argv[1:]:
        analyze(Path(folder))
