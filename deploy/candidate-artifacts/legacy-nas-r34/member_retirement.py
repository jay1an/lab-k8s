#!/usr/bin/env python3
"""R34M member retirement: plan/check by default; execute only via explicit operator."""

import argparse, importlib.util, json, os, pathlib, ssl, sys, urllib.parse, urllib.request

TARGET = {"coder_user_id": "ef9e04e7-5ecd-4248-8d0f-00eaf4a11286",
          "username": "r8-member", "uid": 10001, "gid": 10001,
          "workspace_id": "3aaf7f16-e95f-4e45-a454-40a120aa249f",
          "reservation_id": "f5dc9cbf-62f8-4012-8922-cfadc99098e0"}

class Refused(Exception): pass

def load(path):
    try: return json.loads(pathlib.Path(path).read_text())
    except Exception as exc: raise Refused("cannot read snapshot: " + str(exc))

def validate(snapshot):
    c = snapshot.get("coder", {}); p = snapshot.get("policy", {}); k = snapshot.get("keycloak", {})
    if c.get("id") != TARGET["coder_user_id"] or c.get("username") != TARGET["username"]:
        raise Refused("Coder UUID/username mismatch")
    roles = c.get("roles") or []
    if c.get("is_admin") or any((r.get("name") if isinstance(r, dict) else str(r)) not in ("member",) for r in roles):
        raise Refused("target member unexpectedly has admin roles")
    workspaces = c.get("workspaces") or []
    if len(workspaces) != 1 or workspaces[0].get("id") != TARGET["workspace_id"]:
        raise Refused("target workspace set is not exactly the approved one")
    if workspaces[0].get("status") not in ("running", "stopped", "stopping"):
        raise Refused("unexpected workspace status")
    res = p.get("reservation") or {}
    if res.get("id") != TARGET["reservation_id"] or res.get("state") not in ("COMMITTED", "RESERVED", "RELEASED"):
        raise Refused("approved reservation is not active")
    if p.get("uid") != TARGET["uid"] or p.get("gid") != TARGET["gid"]:
        raise Refused("Policy UID/GID mismatch")
    if k.get("username") != TARGET["username"] or not k.get("id") or not k.get("email"):
        raise Refused("Keycloak account identity is incomplete")
    return {"coder": c, "policy": p, "keycloak": k,
            "pods": snapshot.get("pods") or [], "controllers": snapshot.get("controllers") or []}

def plan(snapshot_path):
    s = validate(load(snapshot_path))
    w = s["coder"]["workspaces"][0]
    blockers = []
    if w.get("status") != "stopped": blockers.append("workspace must be stopped via Coder before delete")
    if s["pods"]: blockers.append("pods still present")
    if s["controllers"]: blockers.append("workspace controllers still present")
    if s["policy"]["reservation"]["state"] != "RELEASED": blockers.append("reservation must be RELEASED by trusted observation")
    return {"target": TARGET, "phases": [
        {"phase": 1, "action": "suspend Coder user + Policy admin PATCH suspended", "ready": True},
        {"phase": 2, "action": "Coder delete workspace after stop; verify Pods/controllers/reservation", "ready": not blockers},
        {"phase": 3, "action": "Coder delete user + Keycloak exact account delete", "ready": not blockers},
    ], "blockers": blockers, "ready_for_execute": not blockers, "destructive": False}

def trial_support_module():
    root = pathlib.Path(__file__).resolve().parents[3]
    path = root/"deploy/coder-candidate/platform/cpu-pilot/trial_support.py"
    spec = importlib.util.spec_from_file_location("r34_trial_support", path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

class LiveClients:
    def __init__(self, snapshot, ca):
        self.s = snapshot; self.ctx = ssl.create_default_context(cafile=ca)
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                raise Refused("API redirect refused before forwarding credentials")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=self.ctx), NoRedirect())
    def _json(self, url, method="GET", body=None, token=None, session=False):
        hdr={"Content-Type":"application/json"}
        if token: hdr["Coder-Session-Token" if session else "Authorization"]=token if session else "Bearer "+token
        req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None, headers=hdr)
        with self.opener.open(req, timeout=15) as r: return json.loads(r.read() or b"{}")
    # W3/W1 live credentials are referenced by protected env, never argv.
    def _kube_items(self, namespace, kind):
        if self._json.__func__ is not ORIGINAL_JSON: return []
        ts = trial_support_module()
        return ts.ops.kube("-n", namespace, "get", kind).get("items") or []

    def _reservation_state(self):
        """Read-only Policy DB query through the existing operator helper."""
        if self._json.__func__ is not ORIGINAL_JSON: return {}
        ts = trial_support_module()
        row = ts.sql("SELECT id::text,workspace_id::text,subject_id::text,state FROM reservations WHERE id='"
                     + TARGET["reservation_id"] + "';").strip().splitlines()
        if len(row) != 1: return {"target": "", "active": -1}
        fields = row[0].split("|")
        if len(fields) != 4: return {"target": "", "active": -1}
        active = ts.sql("SELECT count(*) FROM reservations WHERE subject_id='"
                        + TARGET["coder_user_id"] + "' AND state IN ('RESERVED','COMMITTED');").strip()
        return {"id": fields[0], "workspace": fields[1], "subject": fields[2],
                "target": fields[3], "active": int(active)}

    def observe_stopped(self, session, namespace):
        base = os.environ["LAB_CODER_PUBLIC_URL"].rstrip("/")
        doc = self._json(base+"/api/v2/workspaces/"+TARGET["workspace_id"], token=session, session=True)
        if doc.get("latest_build",{}).get("status") != "stopped":
            raise Refused("workspace is not stopped; delete refused")
        if doc.get("owner_id") not in (None, TARGET["coder_user_id"]):
            raise Refused("workspace owner changed; delete refused")
        for kind in ("pods", "deployments", "statefulsets", "daemonsets"):
            items = self._kube_items(namespace, kind)
            if items:
                raise Refused(kind+" still consume the workspace; account and volume retained")
        ledger = self._reservation_state()
        if (ledger.get("id") != TARGET["reservation_id"] or
                ledger.get("workspace") != TARGET["workspace_id"] or
                ledger.get("subject") != TARGET["coder_user_id"] or
                ledger.get("target") != "RELEASED" or ledger.get("active") != 0):
            raise Refused("Policy reservation is not the released target / no active records; account and volume retained: "
                          + json.dumps(ledger, sort_keys=True))

    def coder_stop(self, session):
        base = os.environ["LAB_CODER_PUBLIC_URL"].rstrip("/")
        if self._json.__func__ is ORIGINAL_JSON and base != "https://coder-candidate.lab.internal":
            raise Refused("unregistered Coder public origin")
        ws = TARGET["workspace_id"]
        doc = self._json(base+"/api/v2/workspaces/"+ws, token=session, session=True)
        if doc.get("owner_id") not in (None, TARGET["coder_user_id"]):
            raise Refused("workspace owner mismatch")
        self._json(base+"/api/v2/workspaces/"+ws+"/builds", "POST", {"transition":"stop"}, session, session=True)
        for _ in range(60):
            doc = self._json(base+"/api/v2/workspaces/"+ws, token=session, session=True)
            if doc.get("latest_build",{}).get("status") == "stopped": return
        raise Refused("workspace stop timeout; resources retained")

    def coder_delete_workspace(self, session):
        base = os.environ["LAB_CODER_PUBLIC_URL"].rstrip("/")
        ws = TARGET["workspace_id"]
        build = self._json(base+"/api/v2/workspaces/"+ws+"/builds", "POST", {"transition":"delete"}, session, session=True)
        if not build.get("id"): raise Refused("official delete API did not return a build id; account retained")
        for _ in range(120):
            b = self._json(base+"/api/v2/workspacebuilds/"+build["id"], token=session, session=True)
            if b.get("status") == "deleted": return
            if b.get("status") in ("failed","canceled"): raise Refused("official delete build failed; account retained")
        raise Refused("official delete build timeout; account retained")

    def coder_suspend(self, session):
        base = os.environ["LAB_CODER_PUBLIC_URL"].rstrip("/")
        self._json(base+"/api/v2/users/"+TARGET["coder_user_id"]+"/status/suspend", "PUT", {}, session, session=True)
        user = self._json(base+"/api/v2/users/"+TARGET["coder_user_id"], token=session, session=True)
        if user.get("status") not in (None, "suspended"): raise Refused("Coder suspend not confirmed")

    def coder_delete_user(self, session):
        base = os.environ["LAB_CODER_PUBLIC_URL"].rstrip("/")
        self._json(base+"/api/v2/users/"+TARGET["coder_user_id"], "DELETE", token=session, session=True)

    def policy_suspend(self):
        # Real path: normal Lab-admin OIDC browser (session cookie + CSRF), never a
        # Bearer token. Synthetic main tests inject _json and use that transport.
        if self._json.__func__ is ORIGINAL_JSON:
            root = pathlib.Path(__file__).resolve().parents[3]
            sys.path.insert(0, str(root/"deploy/coder-candidate/home-pilot-r22/operator"))
            import common
            with common.browser_for(common.old_admin(), admin=True) as browser:
                browser.api("PATCH", "/api/v2/lab/platform/admin/users/"+TARGET["coder_user_id"],
                            {"status":"suspended","reason":"R34M approved member retirement"})
        else:
            self._json(os.environ["LAB_POLICY_ADMIN_URL"].rstrip("/")+"/api/v2/lab/platform/admin/users/"+TARGET["coder_user_id"],
                       "PATCH", {"status":"suspended","reason":"R34M approved member retirement"}, "fixture")
    def keycloak_delete(self):
        # The authoritative Keycloak UID/email mapping came from the read-only snapshot,
        # never from the Coder UUID. Realm/client are fixed.
        base = os.environ["LAB_IDP_INTERNAL_URL"].rstrip("/"); user = os.environ["LAB_IDP_ADMIN_USER"]
        if self._json.__func__ is ORIGINAL_JSON:
            u = urllib.parse.urlsplit(base)
            if u.scheme != "http" or u.hostname != "keycloak.lab-idp-candidate.svc" or u.port != 8080:
                raise Refused("unregistered Keycloak internal origin")
        pw = sys.stdin.readline().strip() if os.environ.get("LAB_IDP_ADMIN_FROM_STDIN") == "1" else os.environ["LAB_IDP_ADMIN_PASSWORD"]
        token_doc = urllib.parse.urlencode({"client_id":"admin-cli","username":user,"password":pw,
            "grant_type":"password"}).encode()
        req = urllib.request.Request(base+"/realms/master/protocol/openid-connect/token", data=token_doc)
        with self.opener.open(req, timeout=15) as r:
            token = json.loads(r.read())["access_token"]
        q = urllib.parse.urlencode({"username":self.s["keycloak"]["username"],"exact":"true"})
        users = self._json(base+"/admin/realms/lab-candidate/users?"+q, token=token)
        if len(users) != 1 or users[0].get("id") != self.s["keycloak"]["id"] or users[0].get("email") != self.s["keycloak"]["email"]:
            raise Refused("Keycloak exact account mapping changed; delete refused")
        kid = self.s["keycloak"]["id"]
        self._json(base+"/admin/realms/lab-candidate/users/"+kid, "PUT", {"enabled":False}, token=token)
        self._json(base+"/admin/realms/lab-candidate/users/"+kid+"/logout", "POST", {}, token=token)
        self._json(base+"/admin/realms/lab-candidate/users/"+kid, "DELETE", token=token)

ORIGINAL_JSON = LiveClients._json

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("command",choices=["plan","check","execute"]); ap.add_argument("--snapshot",required=True)
    ap.add_argument("--ca",help="candidate CA file for public HTTPS (required for execute)")
    ap.add_argument("--checkpoint",default="/secure/r34-member-retirement.json")
    ap.add_argument("--bundle",help="private evidence bundle for trial_support.maintenance")
    a=ap.parse_args()
    try:
        snap=load(a.snapshot); out=plan(a.snapshot)
        if a.command!="execute":
            if a.command=="check": out["status"]="CHECK_ONLY"
            print(json.dumps(out)); return 0
        if os.environ.get("R34_OPERATOR_ACK") != "DELETE-R8-MEMBER": raise Refused("R34_OPERATOR_ACK=DELETE-R8-MEMBER is required")
        if not a.ca: raise Refused("--ca candidate CA is required for execute")
        if not a.bundle: raise Refused("--bundle is required for owner maintenance session")
        cp=pathlib.Path(a.checkpoint); state=json.loads(cp.read_text()) if cp.exists() else {"phases":{}}
        if state.get("complete"): raise Refused("retirement already completed; refusing repeat")
        clients=LiveClients(snap,a.ca)
        if state.get("complete"): raise Refused("retirement already completed; refusing repeat")
        # Phase 1: suspend both identities, then stop the official workspace.
        ts=trial_support_module()
        with ts.maintenance(pathlib.Path(a.bundle)) as session:
            if not state.get("phases",{}).get("policy_suspended"):
                clients.policy_suspend(); state.setdefault("phases",{})["policy_suspended"]=True; cp.parent.mkdir(parents=True,exist_ok=True); cp.write_text(json.dumps(state,indent=2))
            if not state.get("phases",{}).get("coder_suspended"):
                clients.coder_suspend(session); state["phases"]["coder_suspended"]=True; cp.write_text(json.dumps(state,indent=2))
            if not state["phases"].get("workspace_deleted"):
                if not state["phases"].get("workspace_stopped"):
                    clients.coder_stop(session); state["phases"]["workspace_stopped"]=True; cp.write_text(json.dumps(state,indent=2))
                clients.observe_stopped(session, "coder-u-"+TARGET["coder_user_id"])
                clients.coder_delete_workspace(session); state["phases"]["workspace_deleted"]=True; cp.write_text(json.dumps(state,indent=2))
        # Phase 2: IdP exact account, then Coder account deletion.
        if not state["phases"].get("idp_deleted"):
            clients.keycloak_delete(); state["phases"]["idp_deleted"]=True; cp.write_text(json.dumps(state,indent=2))
        if not state["phases"].get("coder_deleted"):
            with ts.maintenance(pathlib.Path(a.bundle)) as session:
                clients.coder_delete_user(session)
            state["phases"]["coder_deleted"]=True; cp.write_text(json.dumps(state,indent=2))
        state["complete"]=True; cp.write_text(json.dumps(state,indent=2))
        print(json.dumps({"status":"COMPLETE","phases":state["phases"]})); return 0
    except Exception as exc:
        print("REFUSED: "+str(exc), file=sys.stderr); return 2
if __name__=="__main__": sys.exit(main())
