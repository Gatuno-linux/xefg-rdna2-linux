# SPDX-License-Identifier: GPL-3.0-or-later
"""Render an isolated OptiScaler INI on stdout. Never edit an installed profile."""
import argparse
import re
import sys
from pathlib import Path


def render(data, multiplier, limit='auto', output='auto', disable_reflex=False):
    if multiplier not in (2,3) or limit not in ('auto','174','177') or output not in ('7','auto'):
        raise ValueError('unsupported lab parameters')
    if (multiplier==2 and limit!='auto') or (multiplier==3 and output!='auto'):
        raise ValueError('untested combination')
    expected={('framegen','fginput'):'nvngxfg',('framegen','fgnvngxreplacement'):'xemfg xmx'}
    changes={('dlssg','overrideinterpolationcount'):str(multiplier-1),
             ('framerate','frameratelimit'):limit,('fakenvapi','lowlatencyoutput'):output}
    if disable_reflex:
        if multiplier!=2 or output!='auto':
            raise ValueError('untested Reflex combination')
        changes['fakenvapi','forcereflex']='1'
    section=''
    result=[]
    seen=set()
    for line in data.decode('utf-8').splitlines(keepends=True):
        header=re.fullmatch(r'\[([^\]]+)\]',line.lstrip('\ufeff').strip())
        if header:
            section=header[1].casefold()
        m=re.fullmatch(r'([ \t]*([\w.]+)[ \t]*=[ \t]*)([^;#\r\n]*?)([ \t]*(?:[;#][^\r\n]*)?\r?\n?)',line)
        if m:
            key=section,m[2].casefold()
            if key in expected or key in changes:
                if key in seen:
                    raise ValueError('duplicate setting')
                seen.add(key)
                if key in expected and m[3].casefold()!=expected[key]:
                    raise ValueError('requires NvngxFG and XeMFG XMX')
                if key in changes:
                    line=m[1]+changes[key]+m[4]
        result.append(line)
    if seen!=expected.keys()|changes.keys():
        raise ValueError('incomplete INI')
    return ''.join(result).encode('utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ini',type=Path)
    parser.add_argument('--multiplier',type=int,required=True)
    parser.add_argument('--limit',default='auto')
    parser.add_argument('--output',default='auto')
    parser.add_argument('--disable-reflex',action='store_true',
                        help='2x lab only. May increase input latency.')
    opts=parser.parse_args()
    sys.stdout.buffer.write(render(opts.ini.read_bytes(),opts.multiplier,opts.limit,opts.output,opts.disable_reflex))
