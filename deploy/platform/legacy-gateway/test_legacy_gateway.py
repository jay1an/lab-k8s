import copy, importlib.util, json, pathlib, tempfile, unittest
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("legacy", HERE/"legacy-gateway.py")
g=importlib.util.module_from_spec(spec); spec.loader.exec_module(g)

def config():
    return {"apps":{"http":{"servers":{"s":{"listen":[".205:443"],"routes":[
        {"match":[{"host":["coder-candidate.lab.internal","coder.lab.apple1ab.site"]}],"handle":[]},
        {"match":[{"host":["idp-candidate.lab.internal","idp.lab.apple1ab.site"]}],"handle":[]},
        {"match":[{"host":["*.apps.coder-candidate.lab.internal","*.apps.lab.apple1ab.site"]}],"handle":[]},
        {"match":[{"host":["other.lab.internal"]}],"handle":[]}]}}},
        "tls":{"certificates":{"load_files":[{"certificate":"/etc/lab-portal/certs/new.pem","key":"/etc/lab-portal/certs/new.key"}]}}}}

class Tests(unittest.TestCase):
    def test_plan_removes_only_old_hosts(self):
        c=config(); plan=g.caddy_plan(c,["/etc/lab-portal/certs/new.pem"])
        self.assertEqual(plan["removed_hosts"],3)
        rendered=plan["rendered"]; hosts=[h for h,_ in g.host_literals(rendered)]
        for old in g.OLD_HOSTS: self.assertNotIn(old,hosts)
        for new in g.NEW_HOSTS: self.assertIn(new,hosts)
        self.assertIn("other.lab.internal",hosts)
        self.assertEqual(plan["removed_hosts"],3)

    def test_incomplete_or_embedded_refused(self):
        c=config(); c["apps"]["http"]["servers"]["s"]["routes"][0]["match"][0]["host"]=["coder.lab.apple1ab.site"]
        with self.assertRaises(ValueError): g.caddy_plan(c,[])
        c=config(); c["apps"]["http"]["servers"]["s"]["routes"][3]["handle"]=[{"x":"coder-candidate.lab.internal"}]
        with self.assertRaises(ValueError): g.caddy_plan(c,[])

    def test_hosts_marker_block_only(self):
        text="127.0.0.1 localhost\n# BEGIN LAB-CANDIDATE-A1\n192.168.1.205 coder-candidate.lab.internal idp-candidate.lab.internal\n# END LAB-CANDIDATE-A1\n192.168.1.205 lab-k8s-api\n"
        plan=g.hosts_plan(text)
        self.assertNotIn("coder-candidate",plan["rendered"]); self.assertIn("lab-k8s-api",plan["rendered"])
        self.assertIn("BEGIN",plan["removed_block"])

    def test_missing_marker_refused(self):
        with self.assertRaises(ValueError): g.hosts_plan("127.0.0.1 localhost\n")

    def test_legacy_exclusive_routes_discarded_and_mixed_kept(self):
        c=config(); server=c["apps"]["http"]["servers"]["s"]
        server["routes"].insert(0, {"match":[{"host":[g.OLD_HOSTS[0]],"path":["/lab/*"]}],
                                     "handle":[{"handler":"static_response","status_code":418}]})
        server["routes"].insert(1, {"match":[{"host":[g.OLD_HOSTS[0]]}],
                                     "handle":[{"handler":"static_response","status_code":421}]})
        c["apps"]["tls"]["connection_policies"]=[{"match":{"sni":[g.OLD_HOSTS[0]]},"certificate_selection":{"any_tag":["old"]}}]
        plan=g.caddy_plan(c,[]); rendered=plan["rendered"]
        text=json.dumps(rendered)
        self.assertNotIn("418",text); self.assertNotIn("421",text)
        self.assertFalse(rendered["apps"]["tls"]["connection_policies"])
        self.assertNotIn('"host": []',text); self.assertNotIn('"sni": []',text)
        hosts=[h for h,_ in g.host_literals(rendered)]
        self.assertIn("coder.lab.apple1ab.site",hosts); self.assertIn("other.lab.internal",hosts)

    def test_cert_removal_keeps_new_and_other_certs(self):
        d=pathlib.Path(tempfile.mkdtemp()); old=d/"candidate.crt"; old.write_text("old cert")
        key=d/"candidate.key"; key.write_text("old key")
        new=d/"lab-apple1ab-new.pem"; new.write_text("new cert"); other=d/"other.pem"; other.write_text("other")
        c=config(); c["apps"]["tls"]["certificates"]["load_files"]=[
            {"certificate":str(new),"key":"new.key"},{"certificate":str(old),"key":str(key)},
            {"certificate":str(other),"key":"other.key"}]
        stripped=g.strip_cert(c,str(old))
        certs=[e["certificate"] for e in stripped["apps"]["tls"]["certificates"]["load_files"]]
        self.assertNotIn(str(old),certs); self.assertIn(str(new),certs); self.assertIn(str(other),certs)
        with self.assertRaises(ValueError): g.strip_cert(config(),str(old))
        with self.assertRaises(ValueError): g.strip_cert(c,str(other))  # unrelated site cert refused

if __name__=="__main__": unittest.main()
