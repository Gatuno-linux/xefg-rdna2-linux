"""Recover the original 460 inputs from a trusted local Git clone."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from check_source_tree import validate_manifest

BASE = 'cf71f1cf7576b0bb3340d2294209f643ad669156'
ROOT = Path(__file__).resolve().parents[1]
if len(sys.argv) != 2:
    raise SystemExit('Usage: python3 tools/restore_external.py PATH_TO_UPSTREAM_CLONE')
inputs = json.loads((ROOT / 'external-sha256.json').read_text())
validate_manifest(inputs)
pending = {}
for name, digest in inputs.items():
    target = ROOT / name
    if target.resolve() != target or target.is_symlink():
        raise SystemExit('Unsafe path: ' + name)
    data = subprocess.check_output(['git', '-C', sys.argv[1], 'cat-file', 'blob', BASE + ':' + name])
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit('Hash mismatch: ' + name)
    if target.exists():
        if target.read_bytes() != data:
            raise SystemExit('Local file differs: ' + name)
    else:
        pending[target] = data
for target, data in pending.items():
    with target.open('xb') as f:
        f.write(data)
print(f'{len(inputs)} verified, {len(pending)} restored')
