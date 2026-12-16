# SPDX-License-Identifier: GPL-3.0-or-later
# Windows-only companion to tests/vulkan_runtime/ab_writer_test.py.
# Run from a Developer PowerShell x64 (cl.exe on PATH). It extracts the
# production WriteAbCsvAtomic from src/FrameGenerator.cpp, compiles it with the
# real Win32 MoveFileExW, and checks publication, previous-file preservation,
# file-in-use, Unicode path and read-only rename failure.
[CmdletBinding()]
param(
    [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
)

$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') {
    throw 'This test needs Windows and the MSVC x64 toolchain.'
}
if (-not (Get-Command cl -ErrorAction SilentlyContinue)) {
    throw 'cl.exe not found. Run this from a Developer PowerShell for VS x64.'
}

$sourcePath = Join-Path $Root 'src\FrameGenerator.cpp'
$source = Get-Content -LiteralPath $sourcePath -Raw
$start = $source.IndexOf('bool WriteAbCsvAtomic(')
$end = $source.IndexOf('void FrameGenerator::FlushFinalizedAbRounds', $start)
if ($start -lt 0 -or $end -lt 0) {
    throw 'WriteAbCsvAtomic was not found in src/FrameGenerator.cpp.'
}
$body = $source.Substring($start, $end - $start)
$lastBrace = $body.LastIndexOf('}')
if ($lastBrace -lt 0) { throw 'WriteAbCsvAtomic body has no closing brace.' }
$body = $body.Substring(0, $lastBrace)

$header = @'
#include "Timing/AbPolicy.h"
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>

namespace Log { template<typename... T> void Warn(T...) {} }
'@

$main = @'
static int failures = 0;
static void expect(bool ok, const char* what) {
    if (!ok) { std::cerr << "FAIL: " << what << "\n"; ++failures; }
}
static std::string read_file(const std::filesystem::path& path) {
    std::ifstream stream(path, std::ios::binary);
    std::string value;
    std::getline(stream, value);
    return value;
}
int wmain() {
    namespace fs = std::filesystem;
    const fs::path tmp = fs::temp_directory_path() /
        (L"xefg_csv_" + std::to_wstring(GetCurrentProcessId()));
    fs::remove_all(tmp);
    fs::create_directories(tmp);
    fs::current_path(tmp);

    expect(WriteAbCsvAtomic(L"out.csv", "first") && read_file(L"out.csv") == "first",
           "normal publication");
    expect(WriteAbCsvAtomic(L"out.csv", "second") && read_file(L"out.csv") == "second",
           "overwrite publication");

    HANDLE held = CreateFileW(L"out.csv", GENERIC_READ, 0, nullptr, OPEN_EXISTING,
                              FILE_ATTRIBUTE_NORMAL, nullptr);
    expect(held != INVALID_HANDLE_VALUE, "open destination without sharing");
    const bool writeWhileHeld = WriteAbCsvAtomic(L"out.csv", "locked");
    if (held != INVALID_HANDLE_VALUE) CloseHandle(held);
    expect(!writeWhileHeld && read_file(L"out.csv") == "second" &&
           !fs::exists(L"out.csv.tmp"), "file in use: previous CSV preserved, temp removed");

    const fs::path unicode = L"caf\u00e9_\u6d4b\u8bd5";
    fs::create_directories(unicode);
    expect(WriteAbCsvAtomic(unicode / L"out.csv", "unicode") &&
           read_file(unicode / L"out.csv") == "unicode", "Unicode directory path");

    SetFileAttributesW(L"out.csv", FILE_ATTRIBUTE_READONLY);
    const bool readOnlyWrite = WriteAbCsvAtomic(L"out.csv", "readonly");
    SetFileAttributesW(L"out.csv", FILE_ATTRIBUTE_NORMAL);
    expect(!readOnlyWrite && read_file(L"out.csv") == "second" &&
           !fs::exists(L"out.csv.tmp"), "read-only rename failure: previous CSV preserved");

    fs::current_path(fs::temp_directory_path());
    fs::remove_all(tmp);
    std::cout << (failures ? "FAIL" : "PASS") << " Windows CSV writer\n";
    return failures ? 1 : 0;
}
'@

$temp = Join-Path $env:TEMP ("xefg_csv_test_" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $temp | Out-Null
try {
    $cpp = Join-Path $temp 'test.cpp'
    Set-Content -LiteralPath $cpp -Value ($header + "`n" + $body + "`n" + $main) -Encoding UTF8
    $exe = Join-Path $temp 'test.exe'
    & cl /nologo /std:c++20 /EHsc /W4 /utf-8 /I (Join-Path $Root 'src') $cpp /Fe:$exe
    if ($LASTEXITCODE -ne 0) { throw 'cl.exe failed' }
    & $exe
    if ($LASTEXITCODE -ne 0) { throw 'Windows CSV writer tests failed' }
}
finally {
    Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
}
