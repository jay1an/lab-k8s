import importlib.util, json, os, pathlib, subprocess, sys, tempfile, unittest
from types import SimpleNamespace
from unittest import mock
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("probe", HERE/"egress-probe.py")
probe=importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)

class Tests(unittest.TestCase):
    def test_classify_http(self):
        cases={200:"http_reached_ok",302:"http_reached_ok",401:"http_reached_auth_required",
               403:"http_reached_forbidden",404:"http_reached_4xx",500:"http_reached_5xx",
               "connect_timeout":"connect_timeout","dns_error":"dns_error"}
        for value,want in cases.items():
            item={"status":"http","code":value} if isinstance(value,int) else {"status":value}
            self.assertEqual(probe.classify_http(item),want,value)

    def test_http_probe_reads_status(self):
        connection = mock.Mock()
        response = connection.getresponse.return_value
        response.status = 403
        response.reason = "Forbidden"
        response.read.return_value = b"{}"
        with mock.patch.object(probe.http_client, "HTTPSConnection", return_value=connection):
            result = probe.http("api.example.invalid", 443, "/health", 1)
        connection.request.assert_called_once()
        connection.close.assert_called_once()
        self.assertEqual(result["code"], 403)
        self.assertEqual(probe.classify_http(result), "http_reached_forbidden")

    def test_dependency_prefers_installed_pip(self):
        for pip_status, expected in (("ok", "pip"), ("missing", "python3 -m pip")):
            with self.subTest(pip_status=pip_status):
                def run_command(name, args, env, timeout):
                    if name == "pip" and "download" in args:
                        return {"status": pip_status}
                    return {"status": "ok"}

                observation = {"status": "ok"}
                with (mock.patch.object(probe, "command", side_effect=run_command),
                      mock.patch.object(probe, "dns", return_value=observation),
                      mock.patch.object(probe, "tls", return_value=observation),
                      mock.patch.object(probe, "http", return_value=observation)):
                    result = probe.probe(SimpleNamespace(no_network=False, timeout=1))
                self.assertEqual(result["dependency"]["pypi"]["launcher"], expected)

    def test_proxy_env_is_sanitized_and_cleared(self):
        env={"https_proxy":"http://user:secret@10.0.0.1:7890","HTTP_PROXY":"http://secret",
             "PIP_EXTRA_INDEX_URL":"https://user:secret@example.invalid/simple",
             "GIT_CONFIG_COUNT":"1","GIT_CONFIG_KEY_0":"http.proxy","GIT_CONFIG_VALUE_0":"http://secret"}
        with mock.patch.dict(os.environ,env,clear=False):
            state=probe.proxy_state()
            self.assertTrue(state["present"])
            self.assertNotIn("secret",json.dumps(state))
            cleaned=probe.isolated_env(pathlib.Path("/tmp/isolate"))
            for key in env: self.assertNotIn(key,cleaned)
            self.assertEqual(cleaned.get("NO_PROXY"),"*")

    def test_required_three_checks_and_sanitize(self):
        doc={"http":{"download":{"status":"error"}},
             "git":{"shallow_clone":{"status":"ok"}},
             "dependency":{"pypi":{"status":"ok"}}}
        self.assertFalse(probe.required_ok(doc))
        doc["http"]["download"]["status"]="ok"; self.assertTrue(probe.required_ok(doc))
        self.assertNotIn("secret",probe.sanitize("https://user:secret@example.invalid/path"))
        env=probe.isolated_env(pathlib.Path("/tmp/isolate"))
        self.assertTrue(env["HOME"].startswith("/tmp/isolate"))
        self.assertEqual(env["PIP_CONFIG_FILE"],"/dev/null")
        self.assertEqual(env["GIT_CONFIG_NOSYSTEM"],"1")

    def test_no_network_document_and_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            out=pathlib.Path(d)/"out.json"
            result=subprocess.run([sys.executable,str(HERE/"egress-probe.py"),"--no-network",
                                   "--timeout","1","--output",str(out)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            doc=json.loads(out.read_text())
            self.assertFalse(doc["network"]); self.assertEqual(doc["schema_version"],1)
            self.assertEqual(doc["mode"],"direct")
            self.assertIn("skipped",doc)
            self.assertFalse(any(pathlib.Path(d).glob("lab-egress-*")))

if __name__=="__main__": unittest.main()
