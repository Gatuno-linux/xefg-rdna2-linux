#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import csv, sys, hashlib, subprocess, collections, shutil
from pathlib import Path
root=Path(sys.argv[1]).resolve(strict=True)
spirv_val = shutil.which('spirv-val')
if not spirv_val:
    sys.exit('spirv-val ausente; validação SPIR-V não verificada')
base=root/'custom/XeMFG XMX/dlssg'
data=base/'xefg_mfg_programs'
if (data/'build_id.txt').read_text().strip()!='cf71f1cf7576':
    sys.exit("Build diferente de 460")
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
errors=[]
checked=set()
for p,h in [(base/'dlssg_to_xefg_intel_is_better.dll','136287336f3bf009cf07edd1d5a93b922aad37d8b2d3f8c4070f845f6bec3253'),(root/'plugins/dlssg_to_xefg_loader.asi','de96c741f8f771e8b6b458ea4dc8e9fcf991b649cfa92ce8d3f763f21899b6c3')]:
    print(p.name,sha(p))
    if sha(p)!=h: errors.append(str(p))
for t in sorted(data.rglob('*.tsv')):
    for row in csv.reader(t.read_text(encoding='utf-8-sig').splitlines(),delimiter='\t'):
        if not row or row[0] in ('program','size_class'): continue
        name=row[0]
        size=None
        if t.name=='programs.tsv':
            name+='.dxil' if t.parent==data else '.spv'
            h=row[1]
            if len(row)>2: size=int(row[2])
        elif t.name=='coopmat_layers.tsv':
            name+='.spv'
            h,size=row[1],int(row[2])
        else:
            if t.name=='unet_chain.tsv': name=row[2]
            elif t.name=='coopmat_programs.tsv': name+='.spv'
            else: name+='.dxbc' if (t.parent/(name+'.dxbc')).exists() else '.dxil'
            h,size=row[-1],int(row[-2])
        p=(t.parent/name).resolve()
        if not p.is_relative_to(data) or not p.is_file() or sha(p)!=h or (size!=None and p.stat().st_size!=size):
            errors.append(str(t.relative_to(data))+' '+name)
        else: checked.add(p)
print('TSV',len(list(data.rglob('*.tsv'))),'verified',collections.Counter(p.suffix for p in checked))
for ext in ['.spv','.dxbc','.dxil']:
    paths=list(data.rglob('*'+ext))
    print(ext,len(paths))
    for p in paths:
        if ext=='.spv':
            r=subprocess.run([spirv_val,'--target-env','vulkan1.3',p],capture_output=True,text=True)
            if r.returncode: errors.append(str(p.relative_to(data))+' '+r.stderr[:140])
        else:
            buf=p.read_bytes()
            if buf[:4]!=b'DXBC' or int.from_bytes(buf[24:28],'little')!=len(buf): errors.append(str(p))
print('errors',len(errors))
for e in errors[:12]: print(e)
sys.exit(bool(errors))
