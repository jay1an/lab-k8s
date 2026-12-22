#!/usr/bin/env python3
"""Test-only entrypoint. Production r57-image-job never selects file/fake modes."""
import json, os, pathlib, sys
try:
    from . import runtime, executors
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import runtime, executors

def main():
    try:
        req=json.loads(sys.stdin.read())
        client=runtime.FileJobClient(os.environ["LAB_R57_JOB_DIR"])
        artifacts=os.environ["LAB_R57_ARTIFACT_DIR"]
        probe=json.loads(pathlib.Path(os.environ["LAB_R57_PROBE_RESULT"]).read_text())
        executor=runtime.FakeExecutor(probe)
        nodes=[n for n in os.environ.get("LAB_R57_ALLOWED_NODES","").split(",") if n]
        result=runtime.run_job(req,client,lambda jid,d:(pathlib.Path(artifacts)/(jid+".oci")),executor,nodes)
        print(json.dumps(result,ensure_ascii=False)); return 0 if result.get("ok") else 1
    except Exception as exc:
        print(json.dumps({"ok":False,"checks":[],"jupyter":False,"reason":str(exc)[:300]},ensure_ascii=False)); return 1
if __name__=="__main__": sys.exit(main())
