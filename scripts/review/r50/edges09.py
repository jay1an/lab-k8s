"""Regression checks for single-account pinning and completed job replay."""
import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest

tree=Path(sys.argv.pop(1)).resolve()
platform=tree/'deploy/platform/exchange_longhorn'
sys.path[:0]=[str(platform),str(tree/'deploy/coder-candidate/r50/cloud/tests')]
import stop_evidence
import test_revoke

class Trial(unittest.TestCase):
    def test_replacement(self):
        binding=json.loads((platform/'tests/fixtures.json').read_text())[0]['binding']
        anchor=json.loads((platform/'tests/anchor-ready.example.json').read_text())
        text=(platform/'tests/state-evidence.example.json').read_text()
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'files'
            path.mkdir()
            for replacement in (False,True):
                obs=json.loads(text.replace('000000000065','000000000099') if replacement else text)
                obs['source']['path']=str(path)
                obs['observed_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
                if replacement:
                    with self.assertRaises(stop_evidence.StopEvidenceError):
                        stop_evidence.validate(obs,binding,path,anchor=anchor)
                else:
                    stop_evidence.validate(obs,binding,path,anchor=anchor)

    def test_purged_replay(self):
        case=test_revoke.ExchangeRevokeTest()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.assertEqual(case.run_revoke(purge_old_credentials=True)['phase'],'complete')
        self.assertEqual(case.run_revoke(purge_old_credentials=True)['phase'],'complete')
        self.assertEqual(len(case.adapters.retire_calls),1)

    def test_unknown_evidence(self):
        result=test_revoke.support.revoke._retired_evidence(dict(
            deployment_present=None,service_present=None,auth_secret_present=None,pods_holding_claim=0))
        self.assertFalse(result)

if __name__=='__main__':
    unittest.main(verbosity=2)
