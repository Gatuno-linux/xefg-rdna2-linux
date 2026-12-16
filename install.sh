#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Ponto de entrada simples do instalador XeFG RDNA 2 Linux.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
    echo "Erro: python3 não encontrado. Instale Python 3.10 ou superior." >&2
    exit 1
fi
exec python3 -B "$root/tools/install.py" "$@"
