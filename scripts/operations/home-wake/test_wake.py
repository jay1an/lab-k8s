import io,json,unittest
from unittest.mock import patch
import wake

class Wake(unittest.TestCase):
    def run_case(self, states, tickets, expected):
        patches=[]
        def request(path,ops=None):
            if ops:
                patches.append(ops)
                self.assertEqual(path,'sharemanagers/vol')
                resp=io.StringIO()
                resp.status=200
                return resp
            if path.startswith('volumeattachments?'):
                self.assertIn('metadata.name%3Dvol',path)
                ticket={'type':'csi-attacher','nodeID':'node'}
                obj={'items':[dict(metadata=dict(name='vol'),spec=dict(volume='vol',
                    attachmentTickets={'key':ticket} if tickets.pop(0) else {}))]}
            else:
                obj={'metadata':{'resourceVersion':'55'},'status':{'state':states.pop(0)}}
            return io.StringIO(json.dumps(obj))
        with patch.object(wake,'request',request),patch.object(wake.time,'sleep'):
            self.assertEqual(wake.nudge('vol'),expected)
        self.assertEqual(len(patches),int(expected))
        if patches:
            self.assertEqual([x['op'] for x in patches[0]],['test','test','add'])
            self.assertEqual(patches[0][1]['value'],'stopped')
    def test_pending(self):self.run_case(['stopping','stopped'],[True,True],True)
    def test_ready(self):self.run_case(['running'],[],False)
    def test_cancelled(self):self.run_case(['stopping'],[False],False)
    def test_stale(self):self.run_case(['stopped'],[False],False)
    def test_bound(self):self.run_case(['stopping']*26,[True]*25,False)
    def test_cold(self):self.run_case(['stopped'],[True],True)
