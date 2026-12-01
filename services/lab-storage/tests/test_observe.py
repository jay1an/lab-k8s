import json, pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from lab_storage import observe

OWNER = "11111111-1111-4111-8111-111111111111"

class Quota:
    def __init__(self): self.values={100000:0}; self.fail=False
    def quota(self, project):
        if self.fail: raise RuntimeError("helper down")
        return {"bytesUsed": self.values.get(project), "blocks": 1024}
    def state(self): return {"accounting": True, "enforcement": True}

class Client:
    def __init__(self, claim_ref=None, replicas=None):
        self.claim_ref=claim_ref or {"name":"registered-claim","namespace":"coder-u-"+OWNER,"uid":"claim-uid"}
        self.replicas=replicas if replicas is not None else [{"metadata":{"name":"r1"},"spec":{"volumeName":"lh-volume","nodeID":"lab-t4-01","diskID":"disk-uuid","diskPath":"/data/longhorn","failedAt":""}}]
    def get(self,kind,name,namespace=None):
        if kind=="PersistentVolumeClaim":
            return {"metadata":{"name":name,"namespace":namespace,"uid":"claim-uid"},"spec":{"volumeName":"registered-pv"}}
        if kind=="PersistentVolume":
            return {"metadata":{"name":name},"spec":{"claimRef":self.claim_ref,"csi":{"driver":"driver.longhorn.io","volumeHandle":"lh-volume"}}}
        if kind=="Volume": return {"metadata":{"name":name},"status":{"currentNodeID":"attach-node"}}
        if kind=="Node": return {"spec":{"disks":{"disk-entry":{"path":"/data/longhorn"}}},"status":{"diskStatus":{"disk-entry":{"diskUUID":"disk-uuid","diskPath":"/data/longhorn"}}}}
        return None
    def list(self,kind,namespace=None): return {"items":self.replicas}

def registry():
    p=pathlib.Path(tempfile.mkdtemp())/"r.json"
    p.write_text(json.dumps({"version":1,"users":{OWNER:{"project_id":100000,"binding":{"namespace":"coder-u-"+OWNER,"claim":"registered-claim","volume":"registered-pv"}}}}))
    return p

class Tests(unittest.TestCase):
    def test_nfs_zero_and_missing(self):
        q=Quota(); o=observe.NFSQuotaObserver(registry(),q,"/")
        self.assertEqual(o.sample(OWNER)["measurement"]["used_bytes"],0)
        self.assertEqual(o.sample(OWNER)["measurement"]["status"],"fresh")
        q.values={100000:None}
        s=o.sample(OWNER); self.assertEqual(s["measurement"]["status"],"unavailable"); self.assertIsNone(s["measurement"]["used_bytes"])
        q.fail=True; s=o.sample(OWNER); self.assertEqual(s["measurement"]["status"],"unavailable")

    def test_real_chain_and_wrong_claim(self):
        ok=observe.LonghornLocator(Client(),registry()).locate(OWNER)
        self.assertEqual(ok["status"],"fresh")
        self.assertEqual(ok["nodes"],[{"name":"lab-t4-01","disk_path":"/data/longhorn"}])
        self.assertNotEqual(ok["nodes"][0]["name"],"attach-node")
        bad=observe.LonghornLocator(Client(claim_ref={"name":"other","namespace":"coder-u-"+OWNER,"uid":"claim-uid"}),registry()).locate(OWNER)
        self.assertEqual(bad["status"],"unavailable"); self.assertEqual(bad["nodes"],[])

    def test_disk_uuid_mapping_and_failed_replica(self):
        c=Client(replicas=[{"spec":{"volumeName":"lh-volume","nodeID":"lab-t4-02","diskID":"disk-uuid","failedAt":"2026-12-01T00:00:00Z"}}])
        s=observe.LonghornLocator(c,registry()).locate(OWNER)
        self.assertEqual(s["nodes"][0]["disk_path"],"/data/longhorn")
        self.assertIn("failedAt",s["nodes"][0])

    def test_producer_w2_fields(self):
        d=observe.producer_document(OWNER,"lh-volume",measurement={"kind":"project_quota","status":"fresh","project_id":100000,"used_bytes":0,"sampled_at":"2026-12-01T00:00:00Z"},location={"kind":"longhorn","status":"fresh","nodes":[{"name":"lab-t4-01","disk_path":"/data/longhorn"}],"observed_at":"2026-12-01T00:00:00Z"})
        for key in ("owner_id","volume_name","backend_kind","observed_at","usage","location"): self.assertIn(key,d)
        self.assertEqual(d["usage"]["source"],"project_quota")

if __name__=="__main__": unittest.main()
