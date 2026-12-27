# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare pre-present spacing, GPU completion spacing and KMS cadence in a capture.

The input is a sanitized capture directory produced by the isolated FFXVI lab
(``prelocal.csv`` and ``drm.csv``).  The module deliberately derives the GPU
completion series only from the calibrated ``present`` + ``gpu_after_ms``
columns so the hypothesis can be replayed on existing evidence without the
original private logs or binaries.

Scope: RX 6950 XT / RADV / 2560x1440 / 180 Hz lab captures.  ``gpu_after_ms``
contains calibrated device timestamps; it is not a physical display timestamp
and does not identify individual pixels or input latency.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from pathlib import Path


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _intervals(values: list[float]) -> list[float]:
    return [b - a for a, b in zip(values, values[1:])]


def _lag1(values: list[float]) -> float | None:
    if len(values) < 3:
        return None
    a = values[:-1]
    b = values[1:]
    try:
        return statistics.correlation(a, b)
    except statistics.StatisticsError:
        return None


def _summary(values: list[float]) -> dict | None:
    if not values:
        return None
    ordered = sorted(values)
    even = [v for i, v in enumerate(values) if i % 2 == 0]
    odd = [v for i, v in enumerate(values) if i % 2 == 1]
    return {
        "count": len(values),
        "median_ms": statistics.median(values),
        "mean_ms": statistics.fmean(values),
        "std_ms": statistics.pstdev(values),
        "p95_ms": ordered[int(len(ordered) * 0.95)],
        "p99_ms": ordered[int(len(ordered) * 0.99)],
        "lag1": _lag1(values),
        "alternating_medians_ms": [
            statistics.median(even) if even else None,
            statistics.median(odd) if odd else None,
        ],
        "pair_sum_std_ms": (
            statistics.pstdev([values[i] + values[i + 1] for i in range(0, len(values) - 1, 2)])
            if len(values) >= 4 else None
        ),
    }


def _transition_medians(rows: list[dict], times_ms: list[float]) -> dict[str, dict]:
    grouped: dict[str, list[float]] = {}
    for prev, cur, a, b in zip(rows, rows[1:], times_ms, times_ms[1:]):
        key = f"{prev.get('role', 'unknown')}->{cur.get('role', 'unknown')}"
        grouped.setdefault(key, []).append(b - a)
    return {
        key: {"count": len(vals), "median_ms": statistics.median(vals)}
        for key, vals in sorted(grouped.items())
        if vals
    }


def analyze_dict(rows: list[dict[str, str]], drm: list[dict[str, str]]) -> dict:
    if not drm:
        raise ValueError("drm.csv has no samples")
    if not rows:
        raise ValueError("prelocal.csv has no rows")
    start = int(drm[0]["sample_ns"]) + 1_500_000_000
    stop = start + 20_000_000_000
    drm_window = [r for r in drm if start <= int(r["sample_ns"]) < stop]
    if len(drm_window) < 3:
        raise ValueError("drm.csv has fewer than three samples in the central window")
    vblank_ms = [int(r["vblank_ns"]) / 1e6 for r in drm_window]
    kms = _intervals(vblank_ms)

    window = [r for r in rows if start <= int(r["present"]) < stop]
    window.sort(key=lambda r: int(r["present"]))
    if len(window) < 3:
        raise ValueError("prelocal.csv has fewer than three presentations in the central window")
    present_ms = [int(r["present"]) / 1e6 for r in window]
    present = _intervals(present_ms)
    completed = [
        (r, (int(r["present"]) + float(r["gpu_after_ms"]) * 1e6) / 1e6)
        for r in window if r.get("gpu_after_ms") not in (None, "")
    ]
    if len(completed) < 3:
        raise ValueError("prelocal.csv has fewer than three calibrated GPU completions")
    complete_rows = [r for r, _ in completed]
    complete_ms = [t for _, t in completed]
    completion = _intervals(complete_ms)

    missing_completion = len(window) - len(completed)
    return {
        "window": {"start_ns": start, "stop_ns": stop,
                   "rows": len(window), "gpu_completion_rows": len(completed),
                   "missing_gpu_completion": missing_completion},
        "kms": _summary(kms),
        "present_entry": _summary(present),
        "gpu_completion": _summary(completion),
        "gpu_completion_transitions": _transition_medians(complete_rows, complete_ms),
        "sequence_gaps": sum(1 for a, b in zip(drm_window, drm_window[1:])
                             if int(b["seq"]) - int(a["seq"]) != 1),
        "vrr_samples": sorted({r.get("vrr_enabled", "") for r in drm_window}),
    }


def analyze_dir(path: Path) -> dict:
    return analyze_dict(_rows(path / "prelocal.csv"), _rows(path / "drm.csv"))


def _fmt(value) -> str:
    if value is None:
        return "—"
    return f"{value:.3f}" if isinstance(value, float) and math.isfinite(value) else str(value)


def format_report(result: dict) -> str:
    lines = [
        "cadência central de 20 s (KMS, entrada de Present e conclusão GPU)",
        f"linhas: {result['window']['rows']} | conclusões GPU: {result['window']['gpu_completion_rows']} "
        f"| sem calibração: {result['window']['missing_gpu_completion']} | gaps KMS: {result['sequence_gaps']} "
        f"| VRR: {', '.join(result['vrr_samples']) or '?'}",
        "série                 n    mediana    desvio      P99   lag1   medianas pares/ímpares",
    ]
    for name, key in (("KMS", "kms"), ("Present (entrada)", "present_entry"),
                      ("Conclusão GPU", "gpu_completion")):
        item = result[key]
        alt = item["alternating_medians_ms"]
        lines.append(
            f"{name:20s} {item['count']:4d} {_fmt(item['median_ms']):>9} "
            f"{_fmt(item['std_ms']):>8} {_fmt(item['p99_ms']):>8} {_fmt(item['lag1']):>7}   "
            f"{_fmt(alt[0])} / {_fmt(alt[1])}"
        )
    lines.append("transições de conclusão GPU (mediana ms):")
    for key, item in result["gpu_completion_transitions"].items():
        lines.append(f"  {key:28s} n={item['count']:4d} med={item['median_ms']:.3f}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="diretório com prelocal.csv e drm.csv")
    parser.add_argument("--json", action="store_true", help="saída JSON estruturada")
    args = parser.parse_args(argv)
    result = analyze_dir(args.capture)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
