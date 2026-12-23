"""Unprivileged tests only. No SSH, root, real runtime or credential prompts."""
from pathlib import Path
import io
import os
import socket
import threading
import time
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'operations/r57'))
import maintenance as m
h=m.host
n='abcd0123abcd0123'


class Maintenance(unittest.TestCase):
    def test_hosts(self):
        self.assertEqual(set(m.nodes),h.HOSTS)
        for name in m.nodes:
            argv=m.launch(name,n)
            if name==m.local:
                self.assertEqual(argv[:2],['/usr/bin/sudo','-k'])
            else:
                self.assertIn('StrictHostKeyChecking=yes',argv)
                self.assertIn('ForwardAgent=no',argv)
                self.assertIn('ControlPath=none',argv)
                self.assertIn(m.channel(name,n)+':'+m.channel(m.local,n),argv)
                self.assertIn('jay1an@192.168.1.'+str(m.nodes[name]),argv)

    def test_only_role_operations(self):
        with patch.object(h,'call') as call:
            for name in m.nodes:
                self.assertEqual(h.dispatch(name,'lab-r57-'+n,'status',None),name.encode())
                for verb in ['shell','import /tmp/other','probe with args','run','unknown']:
                    with self.assertRaises(ValueError):
                        h.dispatch(name,'lab-r57-'+n,verb,None)
                if name!=m.local:
                    for verb in ['create','import','old-delete','probe']:
                        with self.assertRaises(ValueError):
                            h.dispatch(name,'lab-r57-'+n,verb,None)
            call.assert_not_called()

    def test_immutable_probe(self):
        actions=h.commands('lab-r57-'+n,'archive',m.probe_source())
        self.assertIn('R57_PROBE_JSON',actions['probe'][-1])
        self.assertIn(h.REF,actions['probe'])
        self.assertIn('1000:1000',actions['probe'])
        self.assertIn('--read-only',actions['probe'])
        with patch.object(h,'call',return_value=b'REF TYPE DIGEST') as call:
            with self.assertRaises(ValueError):
                h.dispatch(m.local,'lab-r57-'+n,'probe',None)
            self.assertEqual(call.call_count,1)

    def test_reject_archive(self):
        a,b=socket.socketpair()
        with a,b,patch.object(h,'call') as call,patch.object(h,'ARCHIVE_SIZE',5):
            b.sendall(b'wrong')
            with self.assertRaises(ValueError):
                h.dispatch(m.local,'lab-r57-'+n,'import',a)
            call.assert_not_called()

    def test_no_raw_commands(self):
        with patch.object(m,'token',return_value=n),patch.object(m,'request') as request:
            for cmd in [['--namespace','k8s.io','images','list'],['--namespace','lab-r57-'+n,'run','other']]:
                with self.assertRaises(ValueError):
                    m.ctr(cmd)
            request.assert_not_called()

    def test_session_protocol(self):
        with tempfile.TemporaryDirectory() as d,patch.object(m,'token',return_value=n), \
             patch.object(m,'channel',return_value=d+'/local'):
            path=Path(d)/'local'
            server=threading.Thread(target=h.listen,args=(m.local,'lab-r57-'+n,path,os.getuid()),daemon=True)
            server.start()
            try:
                for _ in range(100):
                    try:
                        ready=m.request(m.local,'status')
                        break
                    except OSError:
                        time.sleep(.01)
                else:
                    self.fail('no local listener')
                self.assertEqual(ready,m.local.encode())
                self.assertEqual(path.stat().st_mode & 0o777,0o600)
                with self.assertRaises(RuntimeError):
                    m.request(m.local,'unknown')
                self.assertEqual(m.request(m.local,'status'),ready)
            finally:
                self.assertEqual(m.request(m.local,'close'),b'closed')
                server.join(2)
            self.assertFalse(server.is_alive())
            self.assertFalse(path.exists())

    def test_slot_and_exact_command(self):
        slots=h.slots('lab-r57-'+n)
        self.assertEqual(len(set(slots)),4)
        for i,ns in enumerate(slots):
            command=h.commands(ns,'',m.probe_source())['probe']
            with patch.object(m,'token',return_value=n),patch.object(m,'request',return_value=b'ok') as req, \
                 patch.object(m.sys,'stdout',io.TextIOWrapper(io.BytesIO())):
                m.ctr(command)
                req.assert_called_once_with(m.local,str(i)+'/probe',None)
                with self.assertRaises(ValueError):
                    m.ctr(command+['other'])
            with patch.object(h,'PROBE',m.probe_source()),patch.object(h,'call',side_effect=[
                    (h.REF+' manifest '+h.PIN).encode(),b'ok']) as call:
                self.assertEqual(h.dispatch(m.local,slots[0],str(i)+'/probe',None),b'ok')
                self.assertEqual(call.call_args.args[0],['/usr/bin/ctr',*command])

    def test_sequential_logins(self):
        opened=[]
        def window(argv,**kwargs):
            if 'new-window' in argv:
                self.assertEqual(argv[-1],list(m.nodes)[len(opened)])
                opened.append(argv[-1])
        def active(name,action):
            self.assertIn(name,opened)
            return name.encode()
        with tempfile.TemporaryDirectory() as d,patch.object(m,'base',Path(d)), \
             patch.object(m,'windows',return_value=opened),patch.object(m,'token',return_value=n), \
             patch.object(m.sp,'run',side_effect=window),patch.object(m,'request',side_effect=active):
            m.connect_all()
        self.assertEqual(opened,list(m.nodes))

    def test_failed_login(self):
        with patch.object(m,'token',return_value=n),patch.object(m.sp,'run'), \
             patch.object(m.sp,'check_output',return_value='preflight'), \
             patch.object(m,'request',side_effect=OSError),self.assertRaises(RuntimeError):
            m.connect_all()

    def test_authentication_has_no_forwarded_requests(self):
        name='lab-t4-01'
        with tempfile.TemporaryDirectory() as d,patch.object(m,'base',Path(d)), \
             patch.object(m,'token',return_value=n),patch.dict(os.environ,TMUX_PANE='%3'), \
             patch.object(m.sp,'check_output',side_effect=['',h.ready_title(name,'lab-r57-'+n)]), \
             patch.object(m.time,'sleep'),patch.object(m.socket,'socket') as channel:
            m.waiting(name,n).touch()
            for action in ('status','check','close'):
                with self.assertRaises(ConnectionError):
                    m.request(name,action)
            channel.assert_not_called()
            m.await_listener(name,n,Mock(poll=Mock(return_value=None)))
            self.assertFalse(m.waiting(name,n).exists())

    def test_resume_skips_connected_hosts(self):
        opened=['lab-control-01','lab-control-02']
        def start_window(cmd,**kw):
            if 'new-window' in cmd:
                self.assertNotIn(cmd[-1],opened)
                opened.append(cmd[-1])
        with tempfile.TemporaryDirectory() as d,patch.object(m,'base',Path(d)), \
             patch.object(m,'token',return_value=n),patch.object(m,'windows',return_value=opened), \
             patch.object(m.sp,'run',side_effect=start_window),patch.object(m,'request',side_effect=lambda name,action:name.encode()):
            m.connect_all()
        self.assertEqual(opened,list(m.nodes))

    def test_stale_forward_only(self):
        name='lab-t4-01'
        with tempfile.TemporaryDirectory() as d,patch.object(m,'base',Path(d)):
            path=Path(m.channel(name,n))
            with socket.socket(socket.AF_UNIX) as listener:
                listener.bind(str(path))
                listener.listen()
                with self.assertRaises(RuntimeError):
                    m.clear_disconnected(name,n)
                self.assertTrue(path.exists())
            m.clear_disconnected(name,n)
            self.assertFalse(path.exists())
            path.touch()
            with self.assertRaises(RuntimeError):
                m.clear_disconnected(name,n)
            self.assertTrue(path.exists())

    def test_version_pinned_to_exact_script(self):
        with patch.object(h,'PROBE',m.probe_source()),patch.object(m,'request',
                side_effect=lambda name,key:h.dispatch(name,'lab-r57-'+n,key,None)):
            self.assertTrue(m.current_probe())
            with patch.object(h,'PROBE','old version'):
                self.assertFalse(m.current_probe())

    def test_skip_refresh_or_keep_when_not_interactive(self):
        with patch.object(m,'windows',return_value=list(m.nodes)),patch.object(m,'request') as request:
            with patch.object(m,'current_probe',return_value=True):
                m.refresh_if_needed()
            with patch.object(m,'current_probe',return_value=False), \
                 patch.object(m.sys.stdin,'isatty',return_value=False),self.assertRaises(SystemExit):
                m.refresh_if_needed()
            request.assert_not_called()

    def test_refresh_one_when_idle(self):
        with tempfile.TemporaryDirectory() as d,patch.object(m,'root',Path(d)), \
             patch.object(m,'current_probe',return_value=False),patch.object(m.sys.stdin,'isatty',return_value=True), \
             patch.object(m,'request',return_value=b'closed') as request:
            path=m.root/'target/r57-live/cpu01/runner.lock'
            path.parent.mkdir(parents=True)
            with path.open('a') as active,patch.object(m,'windows',return_value=list(m.nodes)):
                m.fcntl.flock(active,m.fcntl.LOCK_EX)
                with self.assertRaises(SystemExit):
                    m.refresh_if_needed()
                request.assert_not_called()
            with patch.object(m,'windows',side_effect=[list(m.nodes),list(m.nodes),list(m.nodes)[1:]]):
                m.refresh_if_needed()
            request.assert_called_once_with(m.local,'close')

    def test_busy_probe_is_reported_separately(self):
        with tempfile.TemporaryDirectory() as d,patch.object(m,'base',Path(d)), \
             patch.object(m,'connect_all'),patch.object(m,'request',return_value=b'ok'), \
             patch.object(m.sp,'run',return_value=m.sp.CompletedProcess([],75)):
            m.preflight()
            output=(Path(d)/'preflight.log').read_text()
            self.assertIn('Pilot already running',output)
            self.assertNotIn('pilot exit',output)

    def test_preflight(self):
        with tempfile.TemporaryDirectory() as d,patch.object(m,'base',Path(d)), \
             patch.object(m,'connect_all'),patch.object(m,'request',return_value=b'ok'), \
             patch.object(m.sp,'run',return_value=m.sp.CompletedProcess([],0)) as run:
            m.preflight()
            self.assertEqual(run.call_count,1)
            self.assertEqual(run.call_args.args[0][-1],'--probe')
            self.assertIn('pilot exit 0',(Path(d)/'preflight.log').read_text())


if __name__=='__main__':
    unittest.main()
