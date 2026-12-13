import importlib.util, json, pathlib, subprocess, tempfile, unittest
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("cloud", HERE/"cloud-gateway-plan.py")
g=importlib.util.module_from_spec(spec); spec.loader.exec_module(g)

def openssl_cert(directory, sans="cloud.lab.apple1ab.site", days=30):
    directory=pathlib.Path(directory); directory.mkdir(parents=True, exist_ok=True); key=directory/"cloud.key"; cert=directory/"cloud.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-keyout",str(key),
                    "-out",str(cert),"-days",str(days),"-subj","/CN=cloud.lab.apple1ab.site",
                    "-addext","subjectAltName="+",".join("DNS:"+s for s in sans.split(","))],
                   check=True, capture_output=True)
    return cert,key

def config():
    return {"apps": {
        "http": {"servers": {"s": {
            "listen": ["192.168.1.205:443"],
            "routes": [
                {"match": [{"host": ["coder.lab.apple1ab.site"]}], "handle": []},
                {"match": [{"host": ["idp.lab.apple1ab.site"]}], "handle": []},
                {"match": [{"host": ["*.apps.lab.apple1ab.site"]}], "handle": []},
            ],
        }}},
        "tls": {"certificates": {"load_files": [
            {"certificate": "/old.pem", "key": "/old.key"}]}},
    }}

class Tests(unittest.TestCase):
    def test_full_candidate_has_route_cert_and_existing(self):
        d=pathlib.Path(tempfile.mkdtemp()); cert,key=openssl_cert(d)
        result=g.plan(config(),str(cert),str(key),str(cert)); rendered=result["rendered"]
        self.assertIn("cloud.lab.apple1ab.site",g.all_hosts(rendered))
        self.assertEqual(len(rendered["apps"]["tls"]["certificates"]["load_files"]),2)
        self.assertEqual(rendered["apps"]["tls"]["certificates"]["load_files"][0]["certificate"],"/old.pem")
        for host in g.EXISTING: self.assertIn(host,g.all_hosts(rendered))

    def test_expired_certificate_refused(self):
        d=pathlib.Path(tempfile.mkdtemp()); key=d/"cloud.key"; csr=d/"req"; cert=d/"cloud.pem"; ext=d/"ext"
        subprocess.run(["openssl","req","-newkey","rsa:2048","-nodes","-keyout",str(key),"-out",str(csr),
                        "-subj","/CN=cloud.lab.apple1ab.site"],check=True,capture_output=True)
        ext.write_text("subjectAltName=DNS:cloud.lab.apple1ab.site\n")
        subprocess.run(["openssl","x509","-req","-in",str(csr),"-signkey",str(key),"-days","-1",
                        "-extfile",str(ext),"-out",str(cert)],check=True,capture_output=True)
        with self.assertRaises(ValueError): g.plan(config(),str(cert),str(key),str(cert))

    def test_negative_cert_inputs(self):
        d=pathlib.Path(tempfile.mkdtemp()); cert,key=openssl_cert(d)
        with self.assertRaises(ValueError): g.plan(config(),str(d/"missing.pem"),str(key))
        bad=d/"bad.pem"; bad.write_text("not a cert")
        with self.assertRaises(ValueError): g.plan(config(),str(bad),str(key))
        other_dir=d/"other"; other_dir.mkdir(); nc,nk=openssl_cert(other_dir,sans="coder.lab.apple1ab.site")
        with self.assertRaises(ValueError): g.plan(config(),str(nc),str(nk))
        _,other_key=openssl_cert(d/"mismatch",sans="cloud.lab.apple1ab.site")
        with self.assertRaises(ValueError): g.plan(config(),str(cert),str(other_key),str(cert))

if __name__=="__main__": unittest.main()
import importlib.util, pathlib, subprocess, tempfile, unittest
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("cloud", HERE/"cloud-gateway-plan.py")
g=importlib.util.module_from_spec(spec); spec.loader.exec_module(g)

def openssl(*args):
    subprocess.run(["openssl",*args],check=True,capture_output=True)

def chain(directory):
    d=pathlib.Path(directory); d.mkdir(parents=True,exist_ok=True)
    def ca(name, cn, parent=None):
        key=d/(name+".key"); crt=d/(name+".crt"); req=d/(name+".csr"); ext=d/(name+".ext")
        openssl("req","-new","-nodes","-newkey","rsa:2048","-subj","/CN="+cn,"-keyout",str(key),"-out",str(req))
        if parent is None:
            ext.write_text("basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\n")
            openssl("x509","-req","-in",str(req),"-signkey",str(key),"-extfile",str(ext),"-days","5","-out",str(crt))
        else:
            ext.write_text("basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\n")
            openssl("x509","-req","-in",str(req),"-CA",str(parent[0]),"-CAkey",str(parent[1]),"-CAcreateserial","-extfile",str(ext),"-days","5","-out",str(crt))
        return crt,key
    root=ca("root","Test Root")
    inter=ca("inter","Test Intermediate",root)
    leafkey=d/"leaf.key"; leafcsr=d/"leaf.csr"; leafcrt=d/"leaf.crt"; ext=d/"leaf.ext"
    openssl("req","-new","-nodes","-newkey","rsa:2048","-subj","/CN=cloud.lab.apple1ab.site","-keyout",str(leafkey),"-out",str(leafcsr))
    ext.write_text("subjectAltName=DNS:cloud.lab.apple1ab.site\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n")
    openssl("x509","-req","-in",str(leafcsr),"-CA",str(inter[0]),"-CAkey",str(inter[1]),"-CAcreateserial","-extfile",str(ext),"-days","5","-out",str(leafcrt))
    full=d/"leaf-fullchain.pem"; full.write_text(leafcrt.read_text()+inter[0].read_text())
    wrong=ca("wrong","Wrong Intermediate")
    return root[0], full, leafcrt, leafkey, wrong[0]

def chain_config():
    return {"apps": {
        "http": {"servers": {"s": {
            "listen": ["192.168.1.205:443"],
            "routes": [
                {"match": [{"host": ["coder.lab.apple1ab.site"]}], "handle": []},
                {"match": [{"host": ["idp.lab.apple1ab.site"]}], "handle": []},
                {"match": [{"host": ["*.apps.lab.apple1ab.site"]}], "handle": []},
            ],
        }}},
        "tls": {"certificates": {"load_files": []}},
    }}

class ChainTests(unittest.TestCase):
    def test_fullchain_positive_and_missing_or_wrong_chain(self):
        d=pathlib.Path(tempfile.mkdtemp()); root,full,leaf,key,wrong=chain(d)
        self.assertTrue(g.plan(chain_config(),str(full),str(key),str(root)))
        with self.assertRaises(ValueError): g.plan(chain_config(),str(leaf),str(key),str(root))
        # wrong intermediate: combine leaf with an intermediate not issued by root
        bad=d/"bad-chain.pem"; bad.write_text(leaf.read_text()+wrong.read_text())
        with self.assertRaises(ValueError): g.plan(chain_config(),str(bad),str(key),str(root))

if __name__=="__main__": unittest.main()

if __name__=="__main__": unittest.main()
