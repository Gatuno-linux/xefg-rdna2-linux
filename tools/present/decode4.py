# SPDX-License-Identifier: GPL-3.0-or-later
"""Join private layer dumps to fourth.csv, exporting only anonymous IDs."""
import bisect
import csv
import gzip
import json
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path
from chain import read, save


def decode(raw, out):
    ids = json.loads((raw/'ids.json').read_text())

    def anon(h):
        return ids.setdefault(str(h), len(ids))

    selected = {int(r['batch_ns']): r for r in read(out/'fourth.csv')}
    expected = {(t,j): int(cmd) for t,r in selected.items()
                for j,cmd in enumerate(r['cmds'].split())}
    history = defaultdict(list)
    stages = defaultdict(list)
    ops, = raw.glob('ops-*.bin')
    with ops.with_name(ops.name.replace('ops-', 'shaders-')).open() as f:
        for t,h,*s in csv.reader(f):
            key = int(h), int(t)
            if key not in stages:
                history[int(h)].append(int(t))
            stages[key].append(tuple(s))

    def resolve(h, t, seen=()):
        i = bisect.bisect_right(history[h], t)
        if not i and seen:
            return  # stage-free libraries emit no rows
        if not i or h in seen:
            raise ValueError('unknown pipeline or library cycle')
        created = history[h][i-1]
        for s in stages[h,created]:
            if s[0]=='0':
                yield from resolve(int(s[1]), created, seen+(h,))
            else:
                yield s

    patterns, uses, shaders = {}, [], Counter()
    with ops.open('rb') as f, gzip.open(out/'patterns.csv.gz','wt',compresslevel=2) as g:
        writer = csv.writer(g)
        writer.writerow('pattern index opcode a b c d e f g'.split())
        while header := f.read(32):
            t,h,j,n = struct.unpack('<4Q', header)
            if t not in selected:
                f.seek(n*64,1)
                continue
            if expected.pop((t,j)) != anon(h):
                raise ValueError('command mismatch')
            r = selected[t]
            targets = {int(r[k]) for k in ('src','mid','image')}
            bound, seq, counts = {}, [], Counter()
            refs = 0
            for k,*v in struct.iter_unpack('<8Q', f.read(n*64)):
                counts[k] += 1
                if k==1:
                    bound[v[0]] = tuple(sorted(resolve(v[1], v[2])))
                    v[1] = ' '.join(s[1] for s in bound[v[0]])
                    v[2] = 0
                if k in (2,3,4,5,6,7,8,15,16):
                    bp = int(k in (2,3,4))
                    for s in bound[bp]:
                        shaders[s] += 1
                if k in (3,7,8,12,13,14,15,16,28,29,31,32,36):
                    v[0] = anon(v[0])
                    refs += int(k in (13,14,31,32) and v[0] in targets)
                if k in (15,16):
                    v[2] = anon(v[2])
                if 20<=k<=27 or k in (42,43):
                    v[:2] = list(map(anon,v[:2]))
                    refs += int(bool(targets.intersection(v[:2])))
                seq.append((k,*v))
            if len(seq)!=n or any(sum(x[i] for x in seq if x[0]==10)!=counts[10+i]
                                  for i in range(1,4)):
                raise ValueError('truncated commands or barriers')
            key = tuple(seq)
            if key not in patterns:
                patterns[key] = len(patterns)+1
                writer.writerows((patterns[key],i,*x) for i,x in enumerate(seq))
            uses.append(dict(batch_ns=t,cmd_index=j,pattern=patterns[key],refs=refs,
                             **{'op'+str(k):v for k,v in sorted(counts.items())}))
    if expected:
        raise ValueError('missing command')
    save(out/'instances.csv', uses)
    save(out/'shaders.csv', [dict(zip('stage hash bytes x y z entry calls'.split(), (*s,n)))
                             for s,n in shaders.most_common()])
    print(out,len(patterns),len(shaders),sum(x['refs'] for x in uses))


if __name__=='__main__':
    decode(*map(Path,sys.argv[1:]))
