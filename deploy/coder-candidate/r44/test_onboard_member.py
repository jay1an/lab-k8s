import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout
import onboard_member as om

OWNER = "11111111-1111-4111-8111-111111111111"

class Fake:
    def __init__(self):
        self.calls=[]; self.patch=200; self.identity=201
        self.home_status="NOT_CONFIGURED"; self.home_post=202; self.ready=False
        self.coder_id=OWNER; self.policy_id=OWNER; self.ns_ready=True
    def __call__(self, base, method, path, token, body=None, expected=(200,), bearer=True):
        self.calls.append((base, method, path, bearer, body))
        if path.endswith("/users/me") and "api/v2" in path: return 200, {"id": self.coder_id}
        if path.endswith("/lab/platform/me"): return 200, {"subject":{"coder_user_id":self.policy_id,"is_admin":False}}
        if path.startswith("/api/v2/lab/platform/admin/users/") and path.endswith("/home"):
            if method == "GET":
                if self.home_status == "NOT_CONFIGURED": return 200, {"status":"NOT_CONFIGURED"}
                if self.ready: return 200, {"status":"READY","coder_user_id":OWNER,"backend":{"kind":"longhorn","claim":"home-"+OWNER.replace("-",""),"volume_name":"vol-1"}}
                return 200, {"status":self.home_status}
            self.home_status = "READY" if self.home_post == 202 else self.home_status
            return self.home_post, {"status":"PENDING"}
        if path.startswith("/api/v2/lab/platform/admin/users/"):
            return 200, {"subject":{"coder_user_id":OWNER},"limits":{"cpu_millicores":8000,"memory_bytes":34359738368,"gpu_standard":0,"gpu_premium":0,"max_workspaces":2,"scratch_bytes":0,"home_bytes":10737418240}}
        if path.startswith("/api/v2/lab/platform/admin/users/") and method == "PATCH": pass
        if path.startswith("/internal/v1/storage/home/identities"): return self.identity, {}
        if path.startswith("/internal/v1/runtime/desired-state"):
            return 200, {"users":[{"user_id":OWNER,"namespace":"coder-u-"+OWNER,"owner_label":OWNER,"namespace_ready":self.ns_ready}]}
        return 200, {}

def payload():
    return {"coder_user_id":OWNER,"username":"member","linux_uid":31101,"linux_gid":31101,
            "limits":{"cpu_millicores":8000,"memory_bytes":34359738368,"gpu_standard":0,"gpu_premium":0,"max_workspaces":2,"scratch_bytes":0,"home_bytes":10737418240},
            "home":{"requested_bytes":10737418240,"backend_kind":"longhorn"}}

class T(unittest.TestCase):
    def setUp(self):
        self.f=Fake(); self.old=om.call; om.call=self.f
        self.fd, self.path=tempfile.mkstemp(); os.write(self.fd, json.dumps(payload()).encode()); os.close(self.fd)
        for k,v in {"CODER_URL":"https://c","POLICY_URL":"https://p","POLICY_INTERNAL_URL":"http://i","RUNTIME_URL":"http://r","CODER_SESSION_TOKEN":"m","POLICY_ADMIN_TOKEN":"a","STORAGE_RUNTIME_TOKEN":"s","RUNTIME_TOKEN":"rt","NAMESPACE_WAIT_SECONDS":"0","HOME_WAIT_SECONDS":"10"}.items(): os.environ[k]=v
        sys.argv=["x",self.path]
    def tearDown(self): om.call=self.old; os.unlink(self.path)
    def runmain(self):
        out=io.StringIO()
        with redirect_stdout(out): om.main()
        return json.loads(out.getvalue())
    def test_success_notconfigured_posts(self):
        self.f.ready=True; got=self.runmain()
        self.assertEqual(got["stage"],"api_ready_pending_pvc")
        self.assertTrue(any(c[1]=="POST" and c[2].endswith("/home") for c in self.f.calls))
        self.assertEqual(self.f.calls[0][3], False)  # member uses Coder-Session-Token
        self.assertEqual(self.f.calls[2][3], False)  # admin uses session
        self.assertTrue(any(c[3] for c in self.f.calls if c[2].startswith("/internal/")))
        self.assertTrue(any(c[:4] == ("http://i", "POST", "/internal/v1/storage/home/identities", True) for c in self.f.calls))
        self.assertTrue(any(c[:4] == ("http://r", "GET", "/internal/v1/runtime/desired-state", True) for c in self.f.calls))
    def test_cpu_only_limits_must_be_explicit(self):
        spec = payload()
        del spec["limits"]["gpu_standard"]
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(spec, handle)
        with self.assertRaises(SystemExit):
            self.runmain()
        self.assertEqual(self.f.calls, [])
    def test_patch_409_stops_before_identity(self):
        self.f.patch=409; self.f.calls=[]
        # force PATCH path to 409
        def fake(*a, **k):
            if a[1]=="PATCH": self.f.calls.append(a); return 409, {}
            return Fake.__call__(self.f,*a,**k)
        om.call=fake
        with self.assertRaises(SystemExit): self.runmain()
        self.assertFalse(any(c[2].startswith("/internal/") for c in self.f.calls))
    def test_uuid_mismatch(self):
        self.f.policy_id="22222222-2222-4222-8222-222222222222"
        with self.assertRaises(SystemExit): self.runmain()
    def test_namespace_not_ready(self):
        self.f.ns_ready=False
        with self.assertRaises(SystemExit): self.runmain()
    def test_identity_conflict(self):
        self.f.identity=409
        with self.assertRaises(SystemExit): self.runmain()

if __name__=="__main__": unittest.main()
