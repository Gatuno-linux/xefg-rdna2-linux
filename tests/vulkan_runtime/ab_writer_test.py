# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile the production writer on Linux with a local stand-in for MoveFileExW."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
src = (root / 'src/FrameGenerator.cpp').read_text()
start = src.index('bool WriteAbCsvAtomic(')
body = src[start:src.index('void FrameGenerator::FlushFinalizedAbRounds', start)]
body = body[:body.rindex('}')]
header = r'''
#include "Timing/AbPolicy.h"
#include <filesystem>
#include <fstream>
#include <cassert>
namespace Log { template<typename... T> void Warn(T...){ } }
int GetLastError(){return 1;}
constexpr int MOVEFILE_REPLACE_EXISTING=1;
int calls=0;
bool failRename=false;
bool MoveFileExW(const wchar_t *a,const wchar_t *b,int flags){
    ++calls;
    assert(flags==MOVEFILE_REPLACE_EXISTING);
    if(failRename) return false;
    std::filesystem::rename(a,b);
    return true;
}
'''
main = r'''
int main(){
    namespace fs=std::filesystem;
    auto content=[](){std::string s; std::ifstream("out.csv")>>s; return s;};
    assert(WriteAbCsvAtomic("out.csv","first") && calls==1 && content()=="first");
    assert(WriteAbCsvAtomic("out.csv","second") && calls==2 && content()=="second");
    failRename=true;
    assert(!WriteAbCsvAtomic("out.csv","bad") && calls==3 && content()=="second");
    assert(!fs::exists("out.csv.tmp"));
    fs::create_directory("out.csv.tmp");
    assert(!WriteAbCsvAtomic("out.csv","bad") && calls==3 && content()=="second");
    assert(fs::is_directory("out.csv.tmp"));
    fs::remove("out.csv.tmp");
    if(fs::exists("/dev/full")){
        fs::create_symlink("/dev/full","out.csv.tmp");
        assert(!WriteAbCsvAtomic("out.csv","bad") && calls==3 && content()=="second");
    }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp) / 'test.cpp'
    p.write_text(header + body + main)
    exe = p.with_suffix('')
    subprocess.run(['g++', '-std=c++20', '-I', root / 'src', p, '-o', exe], check=True)
    subprocess.run([exe], cwd=tmp, check=True)
print('A/B CSV writer (Linux shim) PASS')
