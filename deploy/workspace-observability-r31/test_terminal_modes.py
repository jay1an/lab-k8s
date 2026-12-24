"""A notebook can look like a fully interactive terminal to isatty()."""
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / 'coder-pilot/workspace'
SOURCE = HERE / 'workspace-monitor.py'
SPEC = importlib.util.spec_from_file_location('monitor', SOURCE)
monitor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(monitor)


@contextmanager
def installed():
    script = (TEMPLATE / 'main.tf').read_text().split("<<'WORKSPACE_STATUS_WRAPPER'\n")[1]
    script = script.split('\nWORKSPACE_STATUS_WRAPPER')[0]
    with tempfile.TemporaryDirectory() as root:
        wrapper = Path(root) / 'workspace-status'
        wrapper.write_text(script.replace('/tmp/coder-bin', str(HERE)) + '\n')
        wrapper.chmod(0o755)
        yield wrapper


def snapshot(extra_env, *args, pseudo=False, stdin=True):
    env = dict(PATH=os.environ['PATH'], HOME='/tmp', TERM='xterm-256color')
    env.update(extra_env)
    with installed() as wrapper:
        cmd = [str(wrapper), '--interval', '0.06', *args]
        if not pseudo:
            return subprocess.check_output(cmd, env=env, text=True, timeout=5, stderr=subprocess.STDOUT)
        master, slave = pty.openpty()
        try:
            subprocess.run(cmd, env=env, stdin=slave if stdin else subprocess.DEVNULL,
                           stdout=slave, stderr=slave, timeout=4, check=True)
            os.set_blocking(master, False)
            return os.read(master, 32768).decode()
        finally:
            os.close(master)
            os.close(slave)


class TerminalModeTests(unittest.TestCase):
    def assert_snapshot(self, text):
        for field in ('工作区资源监控', 'CPU', '内存', '个人盘', 'GPU', '进程'):
            self.assertIn(field, text)
        self.assertEqual(text.count('工作区资源监控'), 1)
        for unexpected in ('Traceback', '\x1b', 'None', 'True', 'q 退出'):
            self.assertNotIn(unexpected, text)

    def test_notebook_with_or_without_pty(self):
        for marker in ('JPY_PARENT_PID', 'JPY_SESSION_NAME'):
            for pseudo in (True, False):
                with self.subTest(marker=marker, pseudo=pseudo):
                    self.assert_snapshot(snapshot({marker: '1'}, pseudo=pseudo))

    def test_incomplete_terminals(self):
        for term in ('', 'dumb', 'unknown', 'missing-terminfo-r73'):
            with self.subTest(term=term):
                self.assert_snapshot(snapshot({'TERM': term}, pseudo=True))
        self.assert_snapshot(snapshot({}, pseudo=True, stdin=False))

    def test_machine_output_is_still_json(self):
        for result in (snapshot({}), snapshot({'JPY_PARENT_PID': '1'}, '--format', 'json', pseudo=True)):
            doc = json.loads(result)
            self.assertEqual(doc['schema_version'], 1)
            self.assertNotIn('processes', doc)
        self.assert_snapshot(snapshot({}, '--format=text'))

    def test_partial_curses_failure_falls_back(self):
        from io import StringIO
        with patch.object(monitor, 'can_interact', return_value=True), \
                patch.object(monitor.curses, 'wrapper', side_effect=monitor.curses.error('initialization')), \
                patch.object(sys, 'argv', ['monitor', '--interval', '0.02']), \
                patch.object(monitor.signal, 'signal'), patch.object(sys, 'stdout', new_callable=StringIO) as output:
            self.assertEqual(monitor.main(), 0)
            self.assert_snapshot(output.getvalue())

    def test_no_double_gpu_query_and_missing_cursor_control(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        args = SimpleNamespace(cgroup_root='/sys/fs/cgroup', home='/tmp', expected_gpus=0,
                               interval=0.02, gpu_tool='not-set', volume='qa')
        screen = Mock()
        screen.getmaxyx.return_value = (16, 80)
        screen.getch.return_value = ord('q')
        with patch.object(monitor.curses, 'curs_set', side_effect=monitor.curses.error('curs_set')), \
                patch.object(monitor.status, 'read_gpus', return_value=('none', [])) as gpu:
            monitor.tui(screen, args)
            gpu.assert_called_once()
            screen.refresh.assert_called_once()

    def test_template_and_canonical_monitor_match(self):
        self.assertEqual(SOURCE.read_bytes(), (TEMPLATE / 'scripts' / SOURCE.name).read_bytes())
        self.assertEqual(monitor.fit_cells('内存 56', 5), '内存 ')


if __name__ == '__main__':
    unittest.main()
