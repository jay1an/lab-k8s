import json, pathlib, tempfile, unittest
import member_retirement as mr

TARGET=mr.TARGET
def snapshot(**over):
    d={"coder":{"id":TARGET["coder_user_id"],"username":TARGET["username"],"is_admin":False,"roles":[],
                "workspaces":[{"id":TARGET["workspace_id"],"status":"stopped"}]},
       "policy":{"reservation":{"id":TARGET["reservation_id"],"state":"RELEASED"},"uid":TARGET["uid"],"gid":TARGET["gid"]},
       "keycloak":{"id":"kc-1","username":TARGET["username"],"email":"r8@example.invalid"},
       "pods":[],"controllers":[]}
    d.update(over); return d

class T(unittest.TestCase):
    def write(self,d):
        f=tempfile.NamedTemporaryFile("w",suffix=".json",delete=False); json.dump(d,f); f.close(); return f.name
    def test_ready(self):
        out=mr.plan(self.write(snapshot())); self.assertTrue(out["ready_for_execute"]); self.assertEqual(out["blockers"],[])
    def test_wrong_uuid(self):
        d=snapshot(); d["coder"]["id"]="00000000-0000-4000-8000-000000000000"
        with self.assertRaises(mr.Refused): mr.plan(self.write(d))
    def test_extra_workspace(self):
        d=snapshot(); d["coder"]["workspaces"].append({"id":"other","status":"stopped"})
        with self.assertRaises(mr.Refused): mr.plan(self.write(d))
    def test_admin_target(self):
        d=snapshot(); d["coder"]["roles"]=["owner"]
        with self.assertRaises(mr.Refused): mr.plan(self.write(d))
    def test_pending_reservation_blocks(self):
        d=snapshot(); d["policy"]["reservation"]["state"]="COMMITTED"
        out=mr.plan(self.write(d)); self.assertFalse(out["ready_for_execute"])
    def test_no_insecure_tls_or_argv_secret(self):
        src=pathlib.Path(mr.__file__).read_text()
        for bad in ("_create_unverified_context", "CERT_NONE", "verify=False"):
            self.assertNotIn(bad, src)
        self.assertNotIn("--password", src); self.assertNotIn("--token", src)

if __name__=="__main__": unittest.main()
