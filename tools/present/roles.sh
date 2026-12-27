#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
here=$(cd "$(dirname "$0")" && pwd)
sed -n '/^struct NGXParameter$/,$p' "$here/../../src/NGX.h" >parameter.inc
objdump -p "$1" | awk '/Ordinal\/Name Pointer/{f=1;next} f && /\+base\[/{print $NF}' >exports
test "$(wc -l <exports)" = 49
{ echo EXPORTS; awk '{print $1 ($1=="NVSDK_NGX_D3D12_EvaluateFeature" ? "" : "=labcore."$1) " @"NR}' exports; } >bridge.def
clang-cl /nologo /O2 /Zl /GS- /c /I. "$here/roles.cpp" /Foroles.obj
x86_64-w64-mingw32-gcc -O2 -Wall -shared -static-libgcc "$here/roles.c" roles.obj bridge.def -o bridge.dll
