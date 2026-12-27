# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression tests for the RDNA 2 launcher and CSV analyzer."""
import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / 'tools'
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
sys.path.insert(0, str(TOOLS))
import rdna2  # noqa: E402

HEADER = ('set,frames,median_ms,mean_ms,min_ms,p90_ms,'
          'gen_median_ms,pass_overflow,status\n')


def row(name, frames=480, median=2.0, mean=2.1, minimum=1.9,
        p90=3.0, gen=1.0, overflow=0, status='ok'):
    return (f'{name},{frames},{median},{mean},{minimum},{p90},'
            f'{gen},{overflow},{status}\n')


def valid_rows(offset=0.0):
    return (row('stock', median=2.0 + offset, mean=2.1 + offset,
                minimum=1.9 + offset) +
            row('wave32', median=1.9 + offset, mean=2.0 + offset,
                minimum=1.8 + offset, p90=2.9) +
            row('wave64', median=1.5 + offset, mean=1.6 + offset,
                minimum=1.4 + offset, p90=2.8))


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.folder = self.root / 'custom/XeMFG XMX/dlssg'
        self.folder.mkdir(parents=True)
        (self.folder / 'dlssg_to_xefg_intel_is_better.dll').touch()
        self.config = self.folder / 'dlssg_to_xefg_ab.txt'
        self.manual = self.folder / 'dlssg_to_xefg_wmma_layers.txt'
        self.csv = self.config.with_suffix('.csv')
        self.probe = self._write('probe.py', probe_source())
        self.game_wait = self._write('game_wait.py', game_wait_source())
        self.game_done = self._write('game_done.py', game_done_source())
        self.launcher_probe = self._write('launcher_probe.py', launcher_probe_source())

    def _write(self, name, text):
        path = self.root / name
        path.write_text(textwrap.dedent(text), encoding='utf-8')
        return path

    def write_csv(self, name, rows):
        path = self.root / name
        path.write_text(HEADER + rows, encoding='utf-8')
        return path

    def analyze(self, files):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            result = rdna2.analyze(files)
        return result, output.getvalue()

    def start_launcher(self, mode, game, result, new_session=True):
        command = [sys.executable, str(self.launcher_probe), mode, str(self.root),
                   str(result), *map(str, game)]
        return subprocess.Popen(command, cwd=REPO, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=new_session)

    def wait_for(self, path, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if path.exists():
                return
            time.sleep(0.02)
        raise AssertionError(f'timeout waiting for {path}')

    def cleanup_process(self, process):
        # The launcher and the game child share this session/process group,
        # even after the launcher itself has already exited.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()

    def test_valid_three_rounds_triages_candidate(self):
        files = [self.write_csv(f'valid{i}.csv', valid_rows(i * 0.01)) for i in range(3)]
        result, _ = self.analyze(files)
        self.assertEqual(result, 'wave64')

    def test_frames_must_be_exactly_480(self):
        for frames in (240, 479, 481):
            with self.subTest(frames=frames):
                files = [self.write_csv(f'f{i}-{frames}.csv', valid_rows()) for i in range(3)]
                files[0].write_text(HEADER + valid_rows().replace('stock,480', f'stock,{frames}'))
                with self.assertRaisesRegex(ValueError, '480'):
                    rdna2.analyze(files)

    def test_missing_csv_is_explicit(self):
        files = [self.write_csv('m0.csv', valid_rows()),
                 self.write_csv('m1.csv', valid_rows()),
                 self.root / 'absent.csv']
        with self.assertRaisesRegex(ValueError, 'ausente'):
            rdna2.analyze(files)

    def test_truncated_header_is_explicit(self):
        path = self.root / 'truncated.csv'
        path.write_text('set,frames\nstock,480\n')
        with self.assertRaisesRegex(ValueError, 'cabeçalho'):
            rdna2.analyze([path])

    def test_header_must_be_exact(self):
        path = self.root / 'header.csv'
        path.write_text(HEADER.rstrip('\n') + ',extra\n' + valid_rows())
        with self.assertRaisesRegex(ValueError, 'cabeçalho'):
            rdna2.analyze([path])

    def test_non_finite_and_invalid_p90_are_rejected(self):
        cases = {
            'nan': valid_rows().replace('stock,480,2.0', 'stock,480,nan'),
            'inf': valid_rows().replace('stock,480,2.0,2.1,1.9,3.0',
                                        'stock,480,2.0,2.1,1.9,inf'),
            'p90-below-median': valid_rows().replace(
                'stock,480,2.0,2.1,1.9,3.0', 'stock,480,2.0,2.1,1.9,1.0'),
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                files = [self.write_csv(f'n{i}-{name}.csv', valid_rows()) for i in range(3)]
                files[0].write_text(HEADER + text)
                with self.assertRaises(ValueError):
                    rdna2.analyze(files)

    def test_overflow_partial_unavailable_are_rejected(self):
        for status, overflow in (('ok', 1), ('partial', 0), ('unavailable', 0)):
            with self.subTest(status=status, overflow=overflow):
                text = valid_rows().replace(
                    'stock,480,2.0,2.1,1.9,3.0,1.0,0,ok',
                    f'stock,480,2.0,2.1,1.9,3.0,1.0,{overflow},{status}')
                files = [self.write_csv(f's{i}-{status}.csv', valid_rows()) for i in range(3)]
                files[0].write_text(HEADER + text)
                with self.assertRaises(ValueError):
                    rdna2.analyze(files)

    def test_same_inode_is_rejected(self):
        first = self.write_csv('same0.csv', valid_rows())
        second = self.write_csv('same1.csv', valid_rows())
        with self.assertRaisesRegex(ValueError, 'repetido'):
            rdna2.analyze([first, second, second])

    def test_duplicate_content_other_inode_is_inconclusive(self):
        first = self.write_csv('dup0.csv', valid_rows())
        second = self.write_csv('dup1.csv', valid_rows())
        third = self.root / 'dup2.csv'
        shutil.copyfile(second, third)
        result, output = self.analyze([first, second, third])
        self.assertEqual(result, 'inconclusivo')
        self.assertIn('idêntico', output)

    def test_lf_crlf_bom_same_measurement_is_inconclusive(self):
        text = valid_rows()
        lf = self.root / 'lf.csv'
        crlf = self.root / 'crlf.csv'
        bom = self.root / 'bom.csv'
        lf.write_bytes((HEADER + text).encode('utf-8'))
        crlf.write_bytes((HEADER + text).replace('\n', '\r\n').encode('utf-8'))
        bom.write_bytes(b'\xef\xbb\xbf' + (HEADER + text).encode('utf-8'))
        result, output = self.analyze([lf, crlf, bom])
        self.assertEqual(result, 'inconclusivo')
        self.assertIn('normalizado', output)

    def test_row_order_same_measurement_is_inconclusive(self):
        text = valid_rows()
        lines = text.splitlines()
        reordered = '\n'.join([lines[0], lines[2], lines[1]]) + '\n'
        first = self.write_csv('order0.csv', text)
        second = self.root / 'order1.csv'
        second.write_text(HEADER + reordered, encoding='utf-8')
        third = self.write_csv('order2.csv', valid_rows(0.01))
        result, _ = self.analyze([first, second, third])
        self.assertEqual(result, 'inconclusivo')

    def test_decimal_places_same_measurement_is_inconclusive(self):
        text = valid_rows()
        formatted = (row('stock', median='2.000000', mean='2.100000', minimum='1.900000',
                         p90='3.000000', gen='1.000000') +
                     row('wave32', median='1.900000', mean='2.000000', minimum='1.800000',
                         p90='2.900000', gen='1.000000') +
                     row('wave64', median='1.500000', mean='1.600000', minimum='1.400000',
                         p90='2.800000', gen='1.000000'))
        first = self.write_csv('decimal0.csv', text)
        second = self.write_csv('decimal1.csv', formatted)
        third = self.write_csv('decimal2.csv', valid_rows(0.01))
        result, _ = self.analyze([first, second, third])
        self.assertEqual(result, 'inconclusivo')

    def test_three_unique_plus_copy_is_inconclusive(self):
        first = self.write_csv('copy0.csv', valid_rows(0.0))
        second = self.write_csv('copy1.csv', valid_rows(0.01))
        third = self.write_csv('copy2.csv', valid_rows(0.02))
        copy = self.root / 'copy3.csv'
        shutil.copyfile(first, copy)
        result, output = self.analyze([first, second, third, copy])
        self.assertEqual(result, 'inconclusivo')
        self.assertIn('idêntico', output)

    def test_all_nine_columns_distinguish_rounds(self):
        # medians/p90 are equal on purpose; only gen_median_ms differs.
        def one_round(gen):
            return (row('stock', gen=gen) +
                    row('wave32', median=2.0, mean=2.1, minimum=1.9, p90=3.0, gen=gen) +
                    row('wave64', median=2.0, mean=2.1, minimum=1.9, p90=3.0, gen=gen))
        files = [self.write_csv(f'nine{i}.csv', one_round(1.0 + i / 10.0)) for i in range(3)]
        result, _ = self.analyze(files)
        self.assertEqual(result, 'stock')

    def test_c_fixtures(self):
        full = [FIXTURES / f'{i}.csv' for i in (0, 1, 2)]
        result, _ = self.analyze(full)
        self.assertEqual(result, 'stock')
        with self.assertRaisesRegex(ValueError, '480|status'):
            rdna2.analyze([FIXTURES / '0.csv', FIXTURES / '1.csv', FIXTURES / '3.csv'])

    def test_two_rounds_are_inconclusive(self):
        files = [self.write_csv(f'two{i}.csv', valid_rows(i * 0.01)) for i in range(2)]
        result, output = self.analyze(files)
        self.assertEqual(result, 'inconclusivo')
        self.assertIn('necessárias 3', output)

    def test_partial_round_never_returns_stock(self):
        files = [self.write_csv(f'p{i}.csv', valid_rows()) for i in range(3)]
        files[0].write_text(HEADER + valid_rows().replace(
            'stock,480,2.0,2.1,1.9,3.0,1.0,0,ok',
            'stock,480,2.0,2.1,1.9,3.0,1.0,0,partial'))
        with self.assertRaises(ValueError):
            rdna2.analyze(files)

    def test_three_percent_and_p90_triage(self):
        def triage(offset, wave32_median):
            return (row('stock', median=2.0 + offset, mean=2.1 + offset,
                        minimum=1.9 + offset) +
                    row('wave32', median=wave32_median + offset, mean=2.0 + offset,
                        minimum=1.8 + offset, p90=2.9) +
                    row('wave64', median=1.95 + offset, mean=2.0 + offset,
                        minimum=1.8 + offset, p90=2.8))
        files = [self.write_csv(f'tr{i}.csv', triage(i * 0.01, 1.9))
                 for i in range(3)]
        result, _ = self.analyze(files)
        self.assertEqual(result, 'wave32')
        files = [self.write_csv(f'below{i}.csv', triage(i * 0.01, 1.95))
                 for i in range(3)]
        result, _ = self.analyze(files)
        self.assertEqual(result, 'stock')

    def test_arguments_exit_code_and_parent_env(self):
        output = self.root / 'probe.json'
        old_dot4 = os.environ.get('XEFG_RDNA2_DOT4')
        os.environ['XEFG_RDNA2_DOT4'] = 'parent'
        try:
            code = rdna2.run('stock', self.root, [
                sys.executable, str(self.probe), str(output), '7', str(self.config),
                'a b', '-x', '--', 'game'])
            self.assertEqual(code, 7)
            self.assertEqual(os.environ['XEFG_RDNA2_DOT4'], 'parent')
            payload = json.loads(output.read_text())
            self.assertEqual(payload['argv'], ['a b', '-x', '--', 'game'])
            self.assertEqual(payload['profile'], 'stock')
            self.assertIsNone(payload['dot4'])
            self.assertIsNone(payload['hybrid'])
        finally:
            if old_dot4 is None:
                os.environ.pop('XEFG_RDNA2_DOT4', None)
            else:
                os.environ['XEFG_RDNA2_DOT4'] = old_dot4

    def test_dispatch_requires_current_session_and_complete_mask(self):
        log = self.root / 'dlssg_to_xefg_intel_is_better.log'
        line = 'wmma_rdna2_dispatch "launch_id":"abc","execute_success":true,'
        log.write_text(line + '"official_hybrid7_executed":true')
        self.assertFalse(rdna2._dispatch_matches(self.root, 'other', 'hybrid7'))
        self.assertTrue(rdna2._dispatch_matches(self.root, 'abc', 'hybrid7'))
        log.write_text(log.read_text() + '\n' + line + '"official_hybrid7_executed":false')
        self.assertFalse(rdna2._dispatch_matches(self.root, 'abc', 'hybrid7'))
        log.write_text(line + '"profile":"stock","used_dot4":false')
        self.assertTrue(rdna2._dispatch_matches(self.root, 'abc', 'stock'))

    def test_mode_environment(self):
        cases = {
            'stock': ('stock', None, None),
            'wave32': (None, '1', None),
            'wave64': (None, '1', 'aa016078:w64'),
            'hybrid7': ('hybrid7', '1', rdna2.HYBRID7_MASK),
            'hybrid7-experimental': ('hybrid7-experimental', '1', rdna2.HYBRID7_MASK),
        }
        old_profile = os.environ.get('XEFG_RDNA2_PROFILE')
        os.environ['XEFG_RDNA2_PROFILE'] = 'hybrid7'
        try:
            for mode, (profile, dot4, hybrid) in cases.items():
                with self.subTest(mode=mode):
                    output = self.root / f'{mode}.json'
                    code = rdna2.run(mode, self.root, [
                        sys.executable, str(self.probe), str(output), '0', str(self.config)])
                    self.assertEqual(code, 0)
                    self.assertEqual(os.environ['XEFG_RDNA2_PROFILE'], 'hybrid7')
                    payload = json.loads(output.read_text())
                    self.assertEqual(payload['profile'], profile)
                    self.assertEqual(payload['dot4'], dot4)
                    if hybrid is None:
                        self.assertIsNone(payload['hybrid'])
                    elif mode in ('hybrid7', 'hybrid7-experimental'):
                        self.assertEqual(payload['hybrid'], hybrid)
                    else:
                        self.assertIn(hybrid, payload['hybrid'])
        finally:
            if old_profile is None:
                os.environ.pop('XEFG_RDNA2_PROFILE', None)
            else:
                os.environ['XEFG_RDNA2_PROFILE'] = old_profile

    def test_hybrid7_refuses_manual_and_ab_configs(self):
        self.config.write_text('ab profile')
        with self.assertRaisesRegex(ValueError, 'A/B'):
            rdna2.run('hybrid7', self.root, ['false'])
        self.assertEqual(self.config.read_text(), 'ab profile')
        self.config.unlink()

        self.manual.write_text('manual layers')
        with self.assertRaisesRegex(ValueError, 'manual'):
            rdna2.run('hybrid7', self.root, ['false'])
        self.assertEqual(self.manual.read_text(), 'manual layers')

    def test_ab_config_lifetime(self):
        output = self.root / 'ab.json'
        code = rdna2.run('ab', self.root, [
            sys.executable, str(self.probe), str(output), '0', str(self.config)])
        self.assertEqual(code, 0)
        payload = json.loads(output.read_text())
        self.assertTrue(payload['config'])
        self.assertEqual(payload['config_text'], rdna2.CONFIG.read_text())
        self.assertFalse(self.config.exists())

    def test_manual_config_is_preserved(self):
        self.config.write_text('manual profile')
        with self.assertRaisesRegex(ValueError, 'A/B'):
            rdna2.run('ab', self.root, ['false'])
        self.assertEqual(self.config.read_text(), 'manual profile')

    def test_manual_wmma_profile_is_preserved(self):
        self.manual.write_text('manual layers')
        with self.assertRaisesRegex(ValueError, 'manual'):
            rdna2.run('ab', self.root, ['false'])
        self.assertEqual(self.manual.read_text(), 'manual layers')

    def test_broken_config_symlink_is_preserved(self):
        self.config.symlink_to(self.root / 'missing-target')
        with self.assertRaisesRegex(ValueError, 'A/B'):
            rdna2.run('ab', self.root, ['false'])
        self.assertTrue(self.config.is_symlink())

    def test_existing_csv_is_refused(self):
        self.csv.write_text('old csv')
        with self.assertRaisesRegex(ValueError, 'CSV anterior'):
            rdna2.run('ab', self.root, ['false'])
        self.assertFalse(self.config.exists())
        self.assertEqual(self.csv.read_text(), 'old csv')

    def test_empty_command_is_rejected_before_config(self):
        with self.assertRaises(ValueError):
            rdna2.run('ab', self.root, [])
        self.assertFalse(self.config.exists())

    def test_missing_command_cleans_own_config(self):
        with self.assertRaises(OSError):
            rdna2.run('ab', self.root, [str(self.root / 'not-a-command')])
        self.assertFalse(self.config.exists())

    def test_replaced_config_is_not_removed(self):
        ready = self.root / 'ready'
        stop = self.root / 'stop'
        result = self.root / 'replaced-result.txt'
        process = self.start_launcher(
            'ab', [sys.executable, str(self.game_wait), str(ready), str(stop)], result)
        try:
            self.wait_for(ready)
            self.wait_for(self.config)
            replacement = self.root / 'replacement.txt'
            replacement.write_text('user replacement')
            os.replace(replacement, self.config)
            stop.write_text('stop')
            process.wait(timeout=8)
            self.assertEqual(self.config.read_text(), 'user replacement')
            self.assertIn('code=0', result.read_text())
        finally:
            self.cleanup_process(process)

    def test_concurrent_launcher_does_not_remove_first_config(self):
        ready = self.root / 'ready'
        stop = self.root / 'stop'
        first_result = self.root / 'first.txt'
        second_result = self.root / 'second.txt'
        first = self.start_launcher(
            'ab', [sys.executable, str(self.game_wait), str(ready), str(stop)], first_result)
        try:
            self.wait_for(ready)
            self.wait_for(self.config)
            second = subprocess.run([
                sys.executable, str(self.launcher_probe), 'ab', str(self.root),
                str(second_result), sys.executable, '-c', 'pass'],
                cwd=REPO, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(second.returncode, 0)
            self.assertIn('ValueError', second_result.read_text())
            self.assertTrue(self.config.exists())
            stop.write_text('stop')
            first.wait(timeout=8)
            self.assertIn('code=0', first_result.read_text())
            self.assertFalse(self.config.exists())
        finally:
            self.cleanup_process(first)

    def test_sigterm_preserves_child_and_cleans_after(self):
        ready = self.root / 'sigterm-ready'
        done = self.root / 'sigterm-done'
        result = self.root / 'sigterm.txt'
        process = self.start_launcher(
            'ab', [sys.executable, str(self.game_done), str(ready), str(done), '0.6'], result)
        try:
            self.wait_for(ready)
            self.wait_for(self.config)
            self.assertTrue(self.config.exists())
            process.send_signal(signal.SIGTERM)
            process.wait(timeout=8)
            self.assertEqual(process.returncode, 143)
            self.assertTrue(done.exists())
            self.assertFalse(self.config.exists())
            self.assertIn('code=143', result.read_text())
        finally:
            self.cleanup_process(process)

    def test_sigint_preserves_child_and_cleans_after(self):
        ready = self.root / 'sigint-ready'
        done = self.root / 'sigint-done'
        result = self.root / 'sigint.txt'
        process = self.start_launcher(
            'ab', [sys.executable, str(self.game_done), str(ready), str(done), '0.6'], result)
        try:
            self.wait_for(ready)
            self.wait_for(self.config)
            self.assertTrue(self.config.exists())
            process.send_signal(signal.SIGINT)
            process.wait(timeout=8)
            self.assertEqual(process.returncode, 130)
            self.assertTrue(done.exists())
            self.assertFalse(self.config.exists())
            self.assertIn('code=130', result.read_text())
        finally:
            self.cleanup_process(process)

    def test_sigterm_in_stock_mode_preserves_child(self):
        ready = self.root / 'stock-ready'
        done = self.root / 'stock-done'
        result = self.root / 'stock-signal.txt'
        process = self.start_launcher(
            'stock', [sys.executable, str(self.game_done), str(ready), str(done), '0.6'], result)
        try:
            self.wait_for(ready)
            self.assertFalse(self.config.exists())
            process.send_signal(signal.SIGTERM)
            process.wait(timeout=8)
            self.assertEqual(process.returncode, 143)
            self.assertTrue(done.exists())
            self.assertIn('code=143', result.read_text())
        finally:
            self.cleanup_process(process)

    def test_sigint_in_non_ab_modes_preserves_child(self):
        for mode in ('stock', 'wave32'):
            with self.subTest(mode=mode):
                ready = self.root / f'{mode}-int-ready'
                done = self.root / f'{mode}-int-done'
                result = self.root / f'{mode}-int.txt'
                process = self.start_launcher(
                    mode, [sys.executable, str(self.game_done), str(ready), str(done), '0.6'],
                    result)
                try:
                    self.wait_for(ready)
                    self.assertFalse(self.config.exists())
                    process.send_signal(signal.SIGINT)
                    process.wait(timeout=8)
                    self.assertEqual(process.returncode, 130)
                    self.assertTrue(done.exists())
                    self.assertIn('code=130', result.read_text())
                finally:
                    self.cleanup_process(process)


def probe_source():
    return '''
    import json, os, sys
    from pathlib import Path
    out = Path(sys.argv[1]); code = int(sys.argv[2]); config = Path(sys.argv[3])
    args = sys.argv[4:]
    payload = {'argv': args, 'profile': os.environ.get('XEFG_RDNA2_PROFILE'),
               'dot4': os.environ.get('XEFG_RDNA2_DOT4'),
               'hybrid': os.environ.get('XEFG_RDNA2_HYBRID'),
               'config': config.exists(),
               'config_text': config.read_text() if config.exists() else None}
    out.write_text(json.dumps(payload))
    sys.exit(code)
    '''


def game_wait_source():
    return '''
    import sys, time
    from pathlib import Path
    Path(sys.argv[1]).write_text('ready')
    while not Path(sys.argv[2]).exists():
        time.sleep(0.02)
    '''


def game_done_source():
    return '''
    import sys, time
    from pathlib import Path
    Path(sys.argv[1]).write_text('ready')
    time.sleep(float(sys.argv[3]))
    Path(sys.argv[2]).write_text('done')
    '''


def launcher_probe_source():
    return '''
    import pathlib, sys
    sys.path.insert(0, {tools!r})
    import rdna2
    mode, root, result = sys.argv[1], pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])
    game = sys.argv[4:]
    try:
        code = rdna2.run(mode, root, game)
    except BaseException as exc:
        result.write_text(f'error={{type(exc).__name__}}:{{exc}}')
        raise
    result.write_text(f'code={{code}}')
    sys.exit(code)
    '''.format(tools=str(TOOLS))


if __name__ == '__main__':
    unittest.main()
