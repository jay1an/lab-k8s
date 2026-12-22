#!/usr/bin/env python3
"""Production r57-image-job stdin/stdout protocol. No fake/file executor switch."""
from __future__ import annotations
import json, os, pathlib, sys
try:
    from . import runtime, oci, executors
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import runtime, oci, executors

def main(argv=None):
    try:
        req=json.loads(sys.stdin.read())
        client=executors.HttpJobClient(os.environ["LAB_R57_W2_URL"],os.environ["LAB_R57_W2_TOKEN_FILE"])
        w3=executors.HttpArtifact(os.environ["LAB_R57_W3_URL"],os.environ["LAB_R57_W3_TOKEN_FILE"])
        downloaded=[]
        def fetch(jid,digest):
            p=w3.fetch(jid,digest); downloaded.append(p); return p
        nodes=[n for n in os.environ.get("LAB_R57_ALLOWED_NODES","").split(",") if n]
        mapping=os.environ.get("LAB_R57_NODE_HELPERS")
        if mapping:
            node_helpers=json.loads(pathlib.Path(mapping).read_text())
        else:
            single=os.environ.get("LAB_R57_NODE_HELPER")
            if not single or len(nodes)!=1: raise runtime.JobError("per-node LAB_R57_NODE_HELPERS required for multiple nodes")
            node_helpers={nodes[0]: single}
        executor=executors.ControlledExecutor(os.environ["LAB_R57_PROBE_HELPER"],node_helpers,nodes)
        try:
            result=runtime.run_job(req,client,fetch,executor,nodes)
        finally:
            for p in downloaded:
                try: pathlib.Path(p).unlink(missing_ok=True)
                except Exception: pass
        print(json.dumps(result,ensure_ascii=False)); return 0 if result.get("ok") else 1
    except Exception as exc:
        print(json.dumps({"ok":False,"checks":[],"jupyter":False,"reason":str(exc)[:300]},ensure_ascii=False)); return 1
if __name__=="__main__": sys.exit(main())
