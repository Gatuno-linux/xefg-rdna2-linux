#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verifica uma instalação gerenciada do XeFG RDNA 2 sem alterar arquivos.

Uso:
    python3 tools/verify_install.py --optiscaler-dir PATH [--report FILE]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

import install  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--optiscaler-dir", required=True, help="pasta que contém OptiScaler.ini")
    parser.add_argument("--report", type=Path, help="grava um relatório JSON sanitizado")
    args = parser.parse_args(argv)
    try:
        root = install.validate_optiscaler_root(Path(args.optiscaler_dir))
    except install.DistError as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1
    rc, errors, state = install.do_verify(root)
    if args.report:
        report = {
            "action": "verify",
            "target": install.sanitize_text(str(root)),
            "exit_code": rc,
            "version": state.get("version") if state else None,
            "build_id": state.get("build_id") if state else None,
            "file_count": len(state.get("files", {})) if state else 0,
            "errors": [install.sanitize_text(item) for item in errors],
        }
        try:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                   encoding="utf-8")
        except OSError as exc:
            print(f"[ERRO] não foi possível gravar relatório: {exc}", file=sys.stderr)
            return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
