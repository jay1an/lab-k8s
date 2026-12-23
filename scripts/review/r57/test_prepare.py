"""Offline checks. No live account, SSH, node, database or image operations."""
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch,Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'operations/r57'))
import prepare as stage
from prepare import host as h, m

header=b'REF TYPE DIGEST SIZE\n'
row=(h.REF+' '+h.MANIFEST_TYPE+' '+h.PIN+' 2G\n').encode()
listing=header+row
cri=json.dumps({'status':{'id':h.CONFIG,'repoDigests':[h.REF]},'info':{'other':'not needed'}}).encode()


class Preparation(unittest.TestCase):
    def test_isolated_roles(self):
        with patch.object(h,'call') as call:
            for node in h.TARGETS:
                with self.assertRaises(ValueError):
                    h.dispatch(node,'ns','cache-import',None)
                command=m.launch(node,'a'*16,staging=True)
                self.assertIn('STAGING=True',command[-1])
                with patch.object(h,'STAGING',True):
                    for action in ('probe','import','create','active-remove','cache-other'):
                        with self.assertRaises(ValueError):
                            h.dispatch(node,'ns',action,None)
            for node in ('lab-control-01','lab-control-02'):
                with self.assertRaises(ValueError):
                    m.launch(node,'a'*16,staging=True)
            call.assert_not_called()

    def test_mismatched_or_duplicate_reference(self):
        for bad in (listing.replace(h.PIN.encode()+b' 2G',b'wrong 2G'),listing+row,
                    listing.replace(h.MANIFEST_TYPE.encode(),b'bad'),b'wrong\n'):
            with patch.object(h,'call',return_value=bad),self.assertRaises(ValueError):
                h.cached_manifest()

    def test_import(self):
        for initial in (header,listing):
            a,b=socket.socketpair()
            with a,b,patch.object(h,'ARCHIVE_SIZE',3),patch.object(h,'ARCHIVE_SHA',hashlib.sha256(b'abc').hexdigest()), \
                 patch.object(h.shutil,'disk_usage',return_value=Mock(free=12<<30)), \
                 patch.object(h,'call',side_effect=[initial,b'',listing] if initial==header else [listing,listing]) as call:
                b.sendall(b'abc')
                self.assertEqual(h.node_action('cache-import',a),b'cached')
                imports=[x.args[0] for x in call.call_args_list if 'import' in x.args[0]]
                self.assertEqual(len(imports),int(initial==header))
                if imports:
                    self.assertEqual(imports[0][1:5],['--namespace','k8s.io','images','import'])
                    self.assertFalse(Path(imports[0][-1]).exists())

    def test_cri_config_and_receipt(self):
        with patch.object(h,'call',side_effect=[listing,cri]):
            self.assertEqual(json.loads(h.node_action('cache-cri',None)),{'status':json.loads(cri)['status']})
        with patch.object(h,'call',side_effect=[listing,cri.replace(h.CONFIG.encode(),b'bad')]),self.assertRaises(ValueError):
            h.node_action('cache-cri',None)

    def test_pipeline_failure(self):
        with patch.object(h,'call',return_value=listing):
            receipt=h.node_action('cache-list',None)
        with patch.object(stage,'request',side_effect=[header,b'cached',receipt,cri]) as call:
            stage.verify_cache(h.TARGETS[0],Path('fixture'))
            self.assertEqual(call.call_count,4)
        for outcome in (ConnectionError(),cri.replace(h.REF.encode(),b'other')):
            with patch.object(stage,'request',side_effect=[receipt,outcome]),self.assertRaises((RuntimeError,ConnectionError)):
                stage.verify_cache(h.TARGETS[1],Path('fixture'))

    def test_restricted_adapters(self):
        with patch.object(stage,'request') as request:
            for args in (['--namespace','k8s.io','images','import'],['inspecti','--output','json','other']):
                with self.assertRaises(ValueError):
                    stage.adapter(h.TARGETS[0],args)
            request.assert_not_called()

    def test_node_selection(self):
        with tempfile.TemporaryDirectory() as path:
            settings=stage.job_settings(Path(path),Path('/test'),{'LAB_POLICY_INTERNAL_LISTEN':'127.0.0.1:1',
                    'LAB_POLICY_PERSONAL_IMAGES_W3_URL':'http://127.0.0.1:2'},'read','lease')
            nodes=json.loads(Path(settings['LAB_R57_NODE_HELPERS']).read_text())
            self.assertEqual(set(nodes),set(h.TARGETS))
            self.assertEqual(len(set(nodes.values())),2)
            rc=subprocess.run([nodes[h.TARGETS[0]],'--node',h.TARGETS[1]],check=False).returncode
            self.assertEqual(rc,2)


if __name__=='__main__':
    unittest.main()
