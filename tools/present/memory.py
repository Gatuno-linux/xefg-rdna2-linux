# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarize a private single-device RADV graph without exporting addresses."""
import csv
import json
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path
from chain import read, save
from fourth import select


def overlaps(x,y):
    m,a,n=x
    k,b,s=y
    return m==k and max(a,b)<min(a+n,b+s)


def analyze(raw,p):
    ids=json.loads((raw/'ids.json').read_text())
    rev={n:int(h) for h,n in ids.items()}
    paths={int(r['present_ns']):r for r in read(p/'paths.csv')}
    stamps={int(r['batch_ns']):r for r in read(p/'stamp.csv')}
    start,stop=min(int(r['copy_submit']) for r in paths.values()),max(paths)
    heavy=set()
    graph=max(raw.glob('graph*'),key=lambda x:x.stat().st_size)
    threads,images,views,addr,buf,mapped={},{},{},{},{},{}
    desc=defaultdict(set)
    heaps=defaultdict(list)
    attachments=defaultdict(set)
    refs=defaultdict(set)
    result=[]
    with next(raw.glob('ops-*')).open('rb') as f:
        while h:=f.read(32):
            t,b,j,n=struct.unpack('<4Q',h)
            if not start<t<stop or n<296:
                f.seek(n*64,1)
                continue
            data=f.read(n*64)
            if len(data)!=n*64:
                raise ValueError('short command')
            counts=Counter(data[::64])
            if (counts[2],counts[3],counts[42])!=(120,162,14):
                continue
            heavy.add(t)
            for op,a,c,*_ in struct.iter_unpack('<8Q',data):
                if op in (13,14,31,32):
                    refs[t].add(a)
                if op in (42,43,23,27):
                    refs[t].update((a,c))
    fourth={r['batch_ns']:r for r in select(p,heavy)}
    heavy=set(fourth)
    snapshots={}
    with graph.open() as f:
        for row in csv.reader(f):
            t,k,*v=row
            if k not in ('begin','caller','submitter','imem','view','desc','descview','attachment','heap','addr','mapped','bmem','cmd'):
                continue
            t=int(t)
            a,b,c,d,e=map(int,v)
            if k in ('caller','submitter'):
                name=struct.pack('<QQ',b,c).split(b'\0')[0]
                threads[t]=(a,'vkd3d_queue' if name==b'vkd3d_queue' else 'other')
            elif k=='imem':
                images[a]=(b,c,d)
                desc[a].clear()
            elif k=='view':
                views[a]=b
            elif k in ('desc','descview'):
                desc[a if k=='desc' else views.get(a,0)].add((b,c))
            elif k=='bmem':
                buf[a]=(b,c)
            elif k=='addr':
                addr[b]=a
            elif k=='mapped':
                mapped[a]=b-c
            elif k=='begin':
                heaps[a].clear()
                attachments[a].clear()
            elif k=='attachment':
                attachments[a].update(views.get(x,0) for x in (b,c) if x)
            elif k=='heap':
                heaps[a].append((b,c))
            elif k=='cmd' and t in heavy:
                r=fourth[t]
                cmds=[rev[int(x)] for x in r['cmds'].split()]
                if cmds[c]!=b:
                    raise ValueError('buffer mismatch')
                if c!=len(cmds)-1:
                    continue
                att=set().union(*(attachments[x] for x in cmds))
                used=refs[t]|att
                ranges=set().union(*(heaps[x] for x in cmds))
                host=[]
                for base,size in ranges:
                    m,o=buf.get(addr.get(base),(None,0))
                    if m in mapped:
                        host.append((mapped[m]+o,size))
                info=dict(batch_ns=t,attachments=len(att),images=len(used),
                          bound=sum(x in images for x in used),heaps=len(ranges),mapped=len(host))
                for role in ('src','mid','image','back'):
                    i=rev[int(paths[int(r['present_ns'])][role])]
                    info[role+'_direct']=int(i in used)
                    info[role+'_size']=images[i][2] if i in images else -1
                    info[role+'_overlap']=sum(overlaps(images[i],images[x]) for x in used
                                              if i in images and x in images) if i in images else -1
                    info[role+'_types']=' '.join(map(str,sorted({ty for ty,_ in desc[i]})))
                    info[role+'_writes_in_heap']=sum(any(lo<=ptr<lo+n for lo,n in host)
                                                      for ty,ptr in desc[i])
                snapshots[t]=info
    generated={x['eval_ns']:x for x in paths.values() if x['role']=='generated'}
    tids={}
    for t in sorted(heavy):
        r=fourth[t]
        path=paths[int(r['present_ns'])]
        info=snapshots[t]
        for key,time in [('eval',path['eval_submit']),('gen_final',generated[path['eval_ns']]['final']),('copy',path['copy_submit']),('heavy',t),('acquire',r['acquire_ns']),
                         ('final',r['final_ns'])]:
            tid,name=threads[int(time)]
            info[key+'_worker']=name+str(tids.setdefault(tid,len(tids)))
        info['gap_us']=(int(r['acquire_ns'])-int(r['returned_ns']))/1000
        info['acquire_us']=(int(r['acquired_ns'])-int(r['acquire_ns']))/1000
        info['copy_return_to_heavy_us']=(int(stamps[t]['submit_ns'])-int(stamps[int(path['copy_submit'])]['returned_ns']))/1000
        result.append(info)
    save(p/'memory.csv',result)
    for k in list(result[0])[1:]:
        print(k,Counter(x[k] for x in result).most_common(3))


if __name__=='__main__':
    analyze(*map(Path,sys.argv[1:]))
