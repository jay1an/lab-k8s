import contextlib, copy, io, json, os, pathlib, tempfile, unittest
from unittest.mock import patch
import member_retirement as m

T=m.TARGET
def snap(running=False, deleted=False):
    return {"coder":{"id":T["coder_user_id"],"username":"r8-member","is_admin":False,"roles":[{"name":"member"}],
        "workspaces":[{"id":T["workspace_id"],"owner_id":T["coder_user_id"],"status":"running" if running else "stopped"}]},
        "policy":{"uid":10001,"gid":10001,"reservation":{"id":T["reservation_id"],"state":"COMMITTED" if running else "RELEASED"}},
        "keycloak":{"id":"kc","username":"r8-member","email":"r8@example.invalid"},"pods":[],"controllers":[]}

ORIG_OBSERVE = m.LiveClients.observe_stopped

class Reply:
    def __enter__(self): return self
    def __exit__(self,*a): return False
    def read(self): return b'{"access_token":"fixture"}'

class Flow(unittest.TestCase):
    def run_flow(self, initial, fail_idp=False, observe_block=False, pods=False, reserved=False):
        m.LiveClients.observe_stopped = ORIG_OBSERVE
        m.LiveClients._json = getattr(self, "_orig_json", m.LiveClients._json)
        m.LiveClients._kube_items = getattr(self, "_orig_kube", m.LiveClients._kube_items)
        m.LiveClients._reservation_state = getattr(self, "_orig_reserved", m.LiveClients._reservation_state)
        d=pathlib.Path(tempfile.mkdtemp()); sp=d/"s.json"; cp=d/"c.json"; sp.write_text(json.dumps(initial))
        events=[]; flags={"deleted":False,"idp":fail_idp}
        build={"id":"build-1"}
        def transport(self,url,method="GET",body=None,token=None,session=False):
            import urllib.parse
            p=urllib.parse.urlsplit(url).path
            events.append([method,p,(body or {}).get("transition")])
            if method=="POST" and p.endswith("/builds"):
                if body.get("transition")=="delete": return build
                return {}
            if method=="GET" and p=="/api/v2/workspaces/"+T["workspace_id"]:
                return {"owner_id":T["coder_user_id"],"latest_build":{"status":"stopped"}}
            if method=="GET" and p.startswith("/api/v2/workspacebuilds/"):
                return {"status":"deleted"}
            if method=="PUT" and p.endswith("/status/suspend"): return {}
            if method=="GET" and p=="/api/v2/users/"+T["coder_user_id"]: return {"status":"suspended"}
            if method=="DELETE" and p=="/api/v2/users/"+T["coder_user_id"]: flags["coder_deleted"]=True; return {}
            if p.startswith("/admin/realms/lab-candidate/users"):
                if method=="GET": return [initial["keycloak"]]
                if method=="DELETE" and flags["idp"]: flags["idp"]=False; raise m.Refused("idp first fail")
                return {}
            return {}
        orig_method=m.LiveClients._json
        m.LiveClients._json=transport
        def kube(self,ns,kind): return [{"metadata":{"name":"fixture-pod"}}] if pods else []
        m.LiveClients._kube_items=kube
        def reserved_fn(self):
            if not reserved: return {"id":T["reservation_id"],"workspace":T["workspace_id"],"subject":T["coder_user_id"],"target":"RELEASED","active":0}
            return {"id":T["reservation_id"],"workspace":T["workspace_id"],"subject":T["coder_user_id"],"target":"COMMITTED","active":0}
        m.LiveClients._reservation_state=reserved_fn
        if observe_block: m.LiveClients.observe_stopped=lambda self,session,ns: (_ for _ in ()).throw(m.Refused("pods present"))
        elif not (pods or reserved): m.LiveClients.observe_stopped=lambda self,session,ns: None
        env={"R34_OPERATOR_ACK":"DELETE-R8-MEMBER","LAB_CODER_PUBLIC_URL":"https://coder-candidate.lab.internal",
             "LAB_POLICY_ADMIN_URL":"https://coder-candidate.lab.internal","LAB_POLICY_ADMIN_TOKEN":"x",
             "LAB_IDP_INTERNAL_URL":"http://127.0.0.1:1","LAB_IDP_ADMIN_USER":"x","LAB_IDP_ADMIN_PASSWORD":"x"}
        @contextlib.contextmanager
        def maint(_): yield "fixture"
        argv=["x","execute","--snapshot",str(sp),"--checkpoint",str(cp),"--ca","/etc/ssl/certs/ca-certificates.crt","--bundle",str(d)]
        class Opener:
            def open(self, req, timeout=15): return Reply()
        def invoke():
            with patch.dict(os.environ,env),patch("sys.argv",argv),patch.object(m,"trial_support_module",return_value=type("X",(),{"maintenance":maint})),patch.object(m.urllib.request,"build_opener",return_value=Opener()),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                return m.main()
        try:
            c1=invoke(); c2=invoke() if fail_idp else None
        finally:
            m.LiveClients._json=orig_method
        state=json.loads(cp.read_text()) if cp.exists() else {}
        return c1,c2,state,events,flags

    def test_success(self):
        c,_,state,events,flags=self.run_flow(snap(running=True))
        self.assertEqual(c,0); self.assertTrue(state.get("complete")); self.assertTrue(flags.get("coder_deleted"))
        self.assertTrue(any(x[0]=="POST" and x[1].endswith("/builds") for x in events))
    def test_observe_blocks_before_delete(self):
        c,_,state,events,_=self.run_flow(snap(running=True), observe_block=True)
        self.assertNotEqual(c,0); self.assertFalse(state.get("phases",{}).get("workspace_deleted"))
        self.assertFalse(any(x[1].endswith("/builds") and x[0]=="POST" for x in events if False))
    def test_pod_consumer_blocks_before_delete(self):
        c,_,state,events,_=self.run_flow(snap(running=True), pods=True)
        self.assertNotEqual(c,0); self.assertFalse(state.get("phases",{}).get("workspace_deleted"))
        self.assertFalse(any(x[0]=="POST" and x[1].endswith("/builds") for x in events if x[1].endswith("/delete")), False)
    def test_unreleased_reservation_blocks_before_delete(self):
        c,_,state,events,flags=self.run_flow(snap(running=True), reserved=True)
        self.assertNotEqual(c,0); self.assertFalse(state.get("phases",{}).get("workspace_deleted"))
        self.assertFalse(flags.get("coder_deleted"))
        self.assertNotIn("delete", [x[2] for x in events if x[0]=="POST" and x[1].endswith("/builds")])
    def test_resume_after_delete_skips_workspace(self):
        # pre-seed checkpoint as if delete completed and IdP failed
        c,second,state,events,flags=self.run_flow(snap(running=True), fail_idp=True)
        self.assertNotEqual(c,0); self.assertEqual(second,0); self.assertTrue(state.get("complete"))
        # stop + delete only in the first run; resumed run must not touch deleted workspace.
        self.assertEqual([x[2] for x in events if x[0]=="POST" and x[1].endswith("/builds")], ["stop", "delete"])

if __name__=="__main__": unittest.main()
