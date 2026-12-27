#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Linux / Proton, XeMFG XMX build 460. One process, no registry changes."""
import argparse
import contextlib
import csv
import hashlib
import io
import math
import os
import secrets
import signal
import subprocess
import sys
from pathlib import Path
from statistics import median

NAMES = ('stock', 'wave32', 'wave64')
MODES = (*NAMES, 'hybrid7', 'hybrid7-experimental', 'ab', 'report')
HYBRID7_MASK = ('efbe3788:w32,50f0c205:w32,a3c3caa1:w32,748b0baf:w32,'
                '55e5d6b9:w32,34517926:w32,3453044:w32')
HEADER = ['set', 'frames', 'median_ms', 'mean_ms', 'min_ms', 'p90_ms',
          'gen_median_ms', 'pass_overflow', 'status']
EXPECTED_FRAMES = 480  # frames=240, two blocks per set
CONFIG = Path(__file__).with_name('rdna2-ab.txt')
ENV_KEYS = ('XEFG_RDNA2_PROFILE', 'XEFG_RDNA2_DOT4', 'XEFG_RDNA2_HYBRID',
            'XEFG_WMMA_DOT4_WAVE64', 'XEFG_WMMA_DOT4_SPLIT',
            'XEFG_WMMA_LAYER_OFF', 'XEFG_GPU_PROFILER',
            'XEFG_D3D12_NATIVE_WMMA', 'XEFG_NATIVE_CHAIN', 'XEFG_RDNA2_COOPMAT')


class _LauncherSignals:
    def __init__(self):
        self.received = 0


@contextlib.contextmanager
def _trap_signals():
    """Remember SIGTERM/SIGINT without raising into the child wait."""
    state = _LauncherSignals()
    previous = {}

    def handler(signum, _frame):
        if state.received == 0:
            state.received = signum

    for signum in (signal.SIGTERM, signal.SIGINT):
        try:
            previous[signum] = signal.signal(signum, handler)
        except (AttributeError, OSError, ValueError):
            pass
    try:
        yield state
    finally:
        for signum, old in previous.items():
            try:
                signal.signal(signum, old)
            except (AttributeError, OSError, ValueError):
                pass


def _number(value, path, name, field):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{path}, {name}: {field} não é número: {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"{path}, {name}: {field} não é finito: {value!r}")
    return number


def _normalized(number):
    if number == 0.0:
        number = 0.0
    return format(number, '.17g')


def _parse_round(raw, path):
    """Parse one already-read CSV buffer and return values + canonical fingerprint."""
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: CSV não é UTF-8: {exc}") from exc
    try:
        reader = csv.DictReader(io.StringIO(text, newline=''))
        if reader.fieldnames != HEADER:
            raise ValueError(
                f"{path}: cabeçalho inválido {reader.fieldnames!r}; esperado {HEADER}")
        rows = list(reader)
    except csv.Error as exc:
        raise ValueError(f"{path}: CSV ilegível: {exc}") from exc

    if len(rows) != len(NAMES):
        raise ValueError(f"{path}: esperadas {len(NAMES)} linhas, obtidas {len(rows)}")
    names = [row.get('set') for row in rows]
    if sorted(names) != sorted(NAMES) or len(set(names)) != len(NAMES):
        raise ValueError(f"{path}: conjuntos incompletos ou duplicados")

    rows_by_name = {}
    for row in rows:
        if None in row:
            raise ValueError(f"{path}: linha com colunas extras")
        if any(row.get(field) is None or row.get(field) == '' for field in HEADER):
            raise ValueError(f"{path}: linha truncada")
        name = row['set']
        try:
            frames = int(row['frames'])
            overflow = int(row['pass_overflow'])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{path}, {name}: frames/pass_overflow inválidos") from exc
        if frames != EXPECTED_FRAMES:
            raise ValueError(
                f"{path}, {name}: frames {frames} != {EXPECTED_FRAMES} "
                "(perfil 240x2 exige 480 pares reais)")
        if overflow != 0:
            raise ValueError(f"{path}, {name}: pass_overflow {overflow}; somente 0 vale")
        if row['status'] != 'ok':
            raise ValueError(
                f"{path}, {name}: status {row['status']!r}; somente 'ok' vale para triagem")

        med = _number(row['median_ms'], path, name, 'median_ms')
        mean = _number(row['mean_ms'], path, name, 'mean_ms')
        minimum = _number(row['min_ms'], path, name, 'min_ms')
        p90 = _number(row['p90_ms'], path, name, 'p90_ms')
        gen = _number(row['gen_median_ms'], path, name, 'gen_median_ms')
        if med <= 0.0 or mean <= 0.0 or minimum <= 0.0 or gen < 0.0:
            raise ValueError(f"{path}, {name}: tempos negativos ou zero")
        if minimum > med:
            raise ValueError(f"{path}, {name}: min_ms {minimum} > median_ms {med}")
        if p90 < med:
            raise ValueError(f"{path}, {name}: p90_ms {p90} < median_ms {med}")
        rows_by_name[name] = (frames, med, mean, minimum, p90, gen, overflow, row['status'])

    values = {}
    canonical = []
    for name in NAMES:
        frames, med, mean, minimum, p90, gen, overflow, status = rows_by_name[name]
        values[name] = (med, p90)
        canonical.append((name, frames, _normalized(med), _normalized(mean),
                          _normalized(minimum), _normalized(p90), _normalized(gen),
                          overflow, status))
    fingerprint = hashlib.sha256(repr(canonical).encode('utf-8')).hexdigest()
    return values, fingerprint


def analyze(files):
    paths = [Path(p) for p in files]
    if not paths:
        raise ValueError('nenhuma rodada informada')

    seen_inodes = set()
    seen_fingerprints = {}
    rounds = []
    duplicate = False
    for path in paths:
        try:
            # One descriptor: identity, hash input and analysis all come from these bytes.
            with path.open('rb') as stream:
                stat = os.fstat(stream.fileno())
                raw = stream.read()
        except OSError as exc:
            raise ValueError(f"{path}: CSV ausente ou inacessível: {exc}") from exc
        key = (stat.st_dev, stat.st_ino)
        if key in seen_inodes:
            raise ValueError(f"{path}: CSV repetido (mesmo inode)")
        seen_inodes.add(key)
        values, fingerprint = _parse_round(raw, path)
        if fingerprint in seen_fingerprints:
            # Any copy is one measurement, not an independent round. This stays
            # inconclusive even when three other files are unique.
            duplicate = True
            continue
        seen_fingerprints[fingerprint] = path
        rounds.append(values)

    if duplicate:
        print('AVISO: CSV com conteúdo normalizado idêntico; '
              'rodada duplicada não conta como evidência independente.')
        return 'inconclusivo'
    if len(rounds) < 3:
        print(f'AVISO: {len(rounds)} rodada(s) independente(s); são necessárias 3.')
        return 'inconclusivo'

    for name in NAMES:
        print(name, 'mediana / p90 (ms, medianas das rodadas)',
              *[round(median(r[name][i] for r in rounds), 4) for i in (0, 1)])
    valid = [name for name in NAMES[1:]
             if all(r[name][0] <= 0.97 * r['stock'][0] and r[name][1] <= r['stock'][1]
                    for r in rounds)]
    return min(valid, key=lambda n: median(r[n][0] for r in rounds), default='stock')


def _cleanup_owned_config(config, key, payload):
    if key is None:
        return
    try:
        if (config.is_file() and not config.is_symlink()
                and os.path.samestat(key, config.stat())
                and config.read_bytes() == payload):
            config.unlink()
    except OSError:
        pass


def _run_child(cmd, env):
    """Run the child to its natural exit; signals only set a flag in _trap_signals."""
    with subprocess.Popen(cmd, env=env) as process:
        try:
            return process.wait()
        except BaseException:
            # Do not abandon the child. If an unexpected Python exception
            # happens, wait for the game instead of killing it or removing the
            # profile while it is still running.
            try:
                process.wait()
            except BaseException:
                pass
            raise


def _exit_for_signal(state, code):
    return 128 + state.received if state.received else code


def _dispatch_matches(folder, launch_id, mode):
    """Read only bounded, session-matched telemetry. Never infer presentation from dispatch."""
    log = folder / 'dlssg_to_xefg_intel_is_better.log'
    try:
        if log.is_symlink() or not log.is_file():
            return False
        with log.open('rb') as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - (4 << 20)))
            lines = stream.read(4 << 20).splitlines()
    except OSError:
        return False
    marker = f'"launch_id":"{launch_id}"'.encode()
    for line in reversed(lines):
        if marker not in line or b'wmma_rdna2_dispatch' not in line:
            continue
        if b'"execute_success":true' not in line:
            return False
        if mode == 'ab':
            return b'"ab_active":true' in line
        if mode == 'stock':
            return b'"profile":"stock"' in line and b'"used_dot4":false' in line
        return b'"official_hybrid7_executed":true' in line
    return False


def _launch_session(cmd, env, folder, mode):
    launch_id = secrets.token_hex(8)
    env['XEFG_RDNA2_LAUNCH_ID'] = launch_id
    code = _run_child(cmd, env)
    if not code and mode in ('stock', 'hybrid7', 'hybrid7-experimental', 'ab'):
        if _dispatch_matches(folder, launch_id, mode):
            print(f'Despacho confirmado no log da sessão {launch_id} ({mode}).', file=sys.stderr)
        else:
            print(f'[AVISO] Despacho {mode} sem confirmação na sessão {launch_id}. '
                  'Confira o log e se o launcher aguardou o jogo.', file=sys.stderr)
    return code


def run(mode, root, cmd):
    root = Path(root)
    folder = root / 'custom/XeMFG XMX/dlssg'
    config = folder / 'dlssg_to_xefg_ab.txt'
    manual = folder / 'dlssg_to_xefg_wmma_layers.txt'
    if not cmd or not (folder / 'dlssg_to_xefg_intel_is_better.dll').is_file():
        raise ValueError('informe a raiz do OptiScaler instalado e o comando')
    if config.exists() or config.is_symlink():
        raise ValueError('perfil A/B já presente ou em uso, operação cancelada')
    if manual.exists() or manual.is_symlink():
        raise ValueError('perfil manual já presente, operação cancelada')

    env = os.environ.copy()
    for key in ENV_KEYS:
        env.pop(key, None)
    if mode == 'stock':
        env['XEFG_RDNA2_PROFILE'] = 'stock'
    else:
        env['XEFG_RDNA2_DOT4'] = '1'
    if mode in ('hybrid7', 'hybrid7-experimental'):
        env['XEFG_RDNA2_PROFILE'] = mode
        env['XEFG_RDNA2_HYBRID'] = HYBRID7_MASK
    elif mode == 'wave64':
        wave64_line = next(
            (line.strip() for line in CONFIG.read_text(encoding='utf-8').splitlines()
             if line.strip().startswith('wave64:')), '')
        if 'layers=' not in wave64_line:
            raise ValueError('perfil wave64 ausente ou sem layers= em tools/rdna2-ab.txt')
        env['XEFG_RDNA2_HYBRID'] = wave64_line.split('layers=', 1)[1].strip()

    if mode != 'ab':
        with _trap_signals() as state:
            if state.received:
                return 128 + state.received
            code = _launch_session(cmd, env, folder, mode)
            return _exit_for_signal(state, code)

    csv_path = config.with_suffix('.csv')
    if csv_path.exists() or csv_path.is_symlink():
        raise ValueError('arquive primeiro o CSV anterior para evitar sobrescrita')
    payload = CONFIG.read_bytes()

    with _trap_signals() as state:
        created = False
        key = None
        try:
            if state.received:
                return 128 + state.received
            try:
                with config.open('xb') as stream:
                    created = True
                    key = os.fstat(stream.fileno())
                    stream.write(payload)
            except BaseException:
                # A failed creation/write is ours; remove the same inode even
                # if the content is incomplete. A user file never gets here.
                if created and key is not None:
                    try:
                        if os.path.samestat(key, config.stat()):
                            config.unlink()
                    except OSError:
                        pass
                raise
            if state.received:
                return 128 + state.received
            code = _launch_session(cmd, env, folder, mode)
        finally:
            if created:
                _cleanup_owned_config(config, key, payload)
        return _exit_for_signal(state, code)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=MODES)
    parser.add_argument('args', nargs='+')
    args = parser.parse_args(argv)
    try:
        if args.mode == 'report':
            print('Candidato para validação visual:', analyze([Path(i) for i in args.args]))
            return 0
        return run(args.mode, Path(args.args[0]), args.args[1:])
    except KeyboardInterrupt:
        print('Interrompido: SIGINT', file=sys.stderr)
        return 130
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as exc:
        print(f'Erro: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
