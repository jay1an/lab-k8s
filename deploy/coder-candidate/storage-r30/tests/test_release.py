#!/usr/bin/env python3
import json, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import release_two_services as R

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td); bundle = root/"bundle"; bundle.mkdir()
        repo = root/"repo"; script = repo/"deploy/coder-candidate/home-pilot-r22/operator/portal_release_r25.py"
        script.parent.mkdir(parents=True); script.write_text("# accepted operator\n")
        ref = "a"*40
        (bundle/"SOURCE_REF").write_text(ref)
        rows = [{"name":"lab-policy","image":"localhost/lab-policy@sha256:"+"a"*64,"manifest_digest":"sha256:"+"a"*64,"source_ref":ref},
                {"name":"lab-portal","image":"localhost/lab-portal@sha256:"+"b"*64,"manifest_digest":"sha256:"+"b"*64,"source_ref":ref}]
        (bundle/"images.json").write_text(json.dumps(rows))
        got_script, got = R.inspect(bundle, repo)
        assert got_script == script and {r["name"] for r in got} == {"lab-policy","lab-portal"}
        rows[0]["name"]="lab-runtime"; (bundle/"images.json").write_text(json.dumps(rows))
        try: R.inspect(bundle, repo)
        except ValueError: pass
        else: raise AssertionError("Runtime image was accepted")
    print("release wrapper OK: exactly Policy+Portal, frozen source, accepted operator required")
if __name__ == "__main__": main()
