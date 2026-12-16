"""Gaming mode lifecycle without touching the real model servers."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from capabilities.gaming import executor as gaming
from contextlib import contextmanager


@contextmanager
def find_patched(**kwargs):
    """Patch _find (which servers "run"); status() uses the one-pass _find_all, routed to it."""
    with patch.object(gaming, '_find', **kwargs) as mock, \
            patch.object(gaming, '_find_all', side_effect=lambda specs: {k: gaming._find(s) for k, s in specs.items()}):
        yield mock


class GamingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {'LLM_BASE_URL': 'http://127.0.0.1:8080/v1',
                    'LLAMA_SERVER': '/tmp/llama-server',
                    'WHISPER_BASE_URL': 'http://127.0.0.1:8081',
                    'WHISPER_SERVER': '/tmp/whisper-server',
                    'GAMING_LAUNCH': ''}   # never start real programs (a loaded .env may set it)
        for patcher in [patch.dict(os.environ, self.env),
                        patch.object(gaming, 'STATE_FILE', Path(self.tmp.name) / 'gaming.json'),
                        patch.object(gaming, '_CHILDREN', [])]:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.llama = Mock()
        self.llama.cmdline.return_value = ['/tmp/llama-server', '-m', '/model.gguf', '--port', '8080', '-c', '16384']
        self.llama.cwd.return_value = self.tmp.name

    def test_stop_restore_exact_command_and_only_previously_running(self):
        live = {'llama': [self.llama], 'whisper': []}
        def find(spec):
            return live['llama' if spec['port'] == 8080 else 'whisper']
        self.llama.terminate.side_effect = lambda: live.update(llama=[])
        child = Mock()
        child.poll.return_value = None
        def launch(command, **kwargs):
            live['llama'] = [self.llama]
            return child
        with find_patched(side_effect=find), patch.object(gaming, '_ready', return_value=True), patch.object(gaming.subprocess, 'Popen', side_effect=launch) as start:
            state = gaming.set_enabled(True)
            self.assertTrue(state['enabled'])
            self.llama.terminate.assert_called_once()
            self.assertEqual(set(gaming._load()['resume']), {'llama'})
            # Repeated enable does not forget the original command.
            gaming.set_enabled(True)
            state = gaming.set_enabled(False)
            self.assertFalse(state['enabled'])
            start.assert_called_once()
            self.assertEqual(start.call_args.args[0], self.llama.cmdline())
            self.assertTrue(start.call_args.kwargs['start_new_session'])
            self.assertEqual(gaming._load()['resume'], {})
            self.assertEqual(gaming.STATE_FILE.stat().st_mode & 0o777, 0o600)
            gaming.set_enabled(False)
            self.assertEqual(start.call_count, 1)

    def test_only_matching_owned_processes(self):
        spec = gaming._specs()['llama']
        def proc(uid, binary, command):
            p = Mock()
            p.info = {'uids': SimpleNamespace(real=uid), 'exe': binary, 'cmdline': command, 'status': 'sleeping'}
            return p
        right = proc(os.getuid(), '/tmp/llama-server', self.llama.cmdline())
        wrong_port = proc(os.getuid(), '/tmp/llama-server', ['/tmp/llama-server', '--port', '9090'])
        wrong_user = proc(os.getuid()+1, '/tmp/llama-server', self.llama.cmdline())
        wrong_binary = proc(os.getuid(), '/other/llama-server', ['/other/llama-server', '--port', '8080'])
        with patch.object(gaming.psutil, 'process_iter', return_value=[right, wrong_port, wrong_user, wrong_binary]):
            self.assertEqual(gaming._find(spec), [right])

    def test_cloud_endpoints_are_not_managed(self):
        with patch.dict(os.environ, {'LLM_BASE_URL':'https://cloud.example/v1', 'WHISPER_BASE_URL':'http://localhost.evil:8081'}):
            self.assertEqual(gaming._specs(), {})
            with self.assertRaises(ValueError): gaming.set_enabled(True)

    def test_start_failure_keeps_recovery_for_retry(self):
        gaming._save({'enabled':True, 'resume':{'llama':{'command':self.llama.cmdline(), 'cwd':self.tmp.name}}})
        with find_patched(return_value=[]), patch.object(gaming.subprocess, 'Popen', side_effect=OSError('failed')):
            state = gaming.set_enabled(False)
        self.assertTrue(state['enabled'])
        self.assertTrue(state['error'])
        self.assertFalse(state['next_enabled'])
        self.assertIn('llama', gaming._load()['resume'])

    def test_stop_failure_reports_actual_running_state(self):
        self.llama.terminate.side_effect = gaming.psutil.AccessDenied()
        with find_patched(return_value=[self.llama]), patch.object(gaming, '_ready', return_value=True):
            state = gaming.set_enabled(True)
        self.assertTrue(state['error'])
        self.assertTrue(state['next_enabled'])
        self.assertTrue(all(s['state']=='ready' for s in state['servers']))

    def test_hanging_server_is_killed(self):
        self.llama.wait.side_effect = [gaming.psutil.TimeoutExpired(8), None]
        with find_patched(side_effect=[[self.llama], [], [], []]), \
                patch.object(gaming, '_ready', return_value=False):
            state = gaming.set_enabled(True)
        self.llama.kill.assert_called_once()
        self.assertFalse(state['error'])
        self.assertTrue(state['enabled'])

    def _sleeper(self):
        import subprocess
        proc = subprocess.Popen(['sleep', '60'], start_new_session=True)
        self.addCleanup(lambda: (proc.kill(), proc.wait()))
        return proc

    def test_run_sh_stops_servers_restarted_by_gaming_mode(self):
        proc = self._sleeper()
        binary = str(Path(gaming.psutil.Process(proc.pid).exe()).resolve())
        state = gaming._load()
        gaming._remember_launched(state, 'llama', proc.pid, binary)
        gaming._save(state)
        self.assertEqual(gaming.stop_launched(timeout=3), 1)
        proc.wait(timeout=3)
        self.assertIsNotNone(proc.poll())
        self.assertEqual(gaming._load()['launched'], [])
        self.assertEqual(gaming.stop_launched(), 0)          # nothing left, nothing else touched

    def test_reused_pid_is_never_killed(self):
        proc = self._sleeper()
        binary = str(Path(gaming.psutil.Process(proc.pid).exe()).resolve())
        for record in [{'key': 'llama', 'pid': proc.pid, 'create_time': 1.0, 'binary': binary},      # other start time
                       {'key': 'llama', 'pid': proc.pid, 'create_time': gaming.psutil.Process(proc.pid).create_time(),
                        'binary': '/tmp/llama-server'}]:                                              # other program
            gaming._save({'enabled': False, 'resume': {}, 'error': '', 'launched': [record]})
            self.assertEqual(gaming.stop_launched(timeout=1), 0)
            self.assertIsNone(proc.poll())

    def test_restart_records_launched_server(self):
        child = Mock(pid=4242)
        with find_patched(side_effect=[[], [self.llama], [self.llama], [], []]), \
                patch.object(gaming, '_ready', return_value=True), \
                patch.object(gaming.subprocess, 'Popen', return_value=child), \
                patch.object(gaming.psutil, 'Process', return_value=Mock(create_time=Mock(return_value=123.0))):
            gaming._save({'enabled': True, 'resume': {'llama': {'command': self.llama.cmdline(), 'cwd': self.tmp.name}},
                          'error': ''})
            gaming.set_enabled(False)
        self.assertEqual(gaming._load()['launched'],
                         [{'key': 'llama', 'pid': 4242, 'create_time': 123.0, 'binary': '/tmp/llama-server'}])

    def test_status_scans_process_table_once(self):
        with patch.object(gaming.psutil, 'process_iter', return_value=[]) as scan:
            gaming.status()
        scan.assert_called_once()

    def test_concurrent_transition_rejected(self):
        gaming._LOCK.acquire()
        try:
            with self.assertRaises(RuntimeError): gaming.set_enabled(True)
        finally:
            gaming._LOCK.release()

    def test_api(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from api.controls import router
        app=FastAPI()
        app.include_router(router)
        client=TestClient(app, base_url="http://127.0.0.1:8000")
        with find_patched(return_value=[]):
            self.assertFalse(client.get('/api/gaming').json()['enabled'])
            self.assertTrue(client.post('/api/gaming', json={'enabled':True}).json()['enabled'])
            self.assertFalse(client.post('/api/gaming', json={'enabled':False}).json()['enabled'])
        self.assertEqual(client.post('/api/gaming', json={}).status_code,422)


class GamingLaunchTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(gaming, '_CHILDREN', [])
        patcher.start()
        self.addCleanup(patcher.stop)

    def _procs(self, *names):
        return [SimpleNamespace(info={'name': n, 'uids': SimpleNamespace(real=os.getuid())}) for n in names]

    def test_launches_configured_app_when_not_running(self):
        with patch.dict(os.environ, {'GAMING_LAUNCH': 'steam -silent'}), \
                patch.object(gaming.psutil, 'process_iter', return_value=self._procs('bash')), \
                patch.object(gaming.shutil, 'which', return_value='/usr/bin/steam'), \
                patch.object(gaming.subprocess, 'Popen') as start:
            self.assertEqual(gaming._launch_apps(), ['steam'])
        self.assertEqual(start.call_args.args[0], ['steam', '-silent'])
        self.assertTrue(start.call_args.kwargs['start_new_session'])

    def test_skips_running_or_unconfigured(self):
        with patch.dict(os.environ, {'GAMING_LAUNCH': 'steam -silent'}), \
                patch.object(gaming.psutil, 'process_iter', return_value=self._procs('steam')), \
                patch.object(gaming.shutil, 'which', return_value='/usr/bin/steam'), \
                patch.object(gaming.subprocess, 'Popen') as start:
            self.assertEqual(gaming._launch_apps(), [])
        start.assert_not_called()
        with patch.dict(os.environ, {'GAMING_LAUNCH': ''}), patch.object(gaming.subprocess, 'Popen') as start:
            self.assertEqual(gaming._launch_apps(), [])
        start.assert_not_called()
