#!/usr/bin/env python3
"""R50 exchange Longhorn candidate/observation and encrypted backup CLI (no production access)."""
import argparse, json, pathlib, sys
try:
    from . import contract, verify, vault as vault_mod
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import contract, verify
    import vault as vault_mod

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    g = sub.add_parser("candidate"); g.add_argument("--rows", required=True); g.add_argument("--enable", action="store_true"); g.add_argument("--output")
    v = sub.add_parser("verify"); v.add_argument("--candidate", required=True); v.add_argument("--ready"); v.add_argument("--observation", required=True); v.add_argument("--storage-id"); v.add_argument("--output")
    b = sub.add_parser("backup"); b.add_argument("--binding", required=True); b.add_argument("--source", required=True); b.add_argument("--snapshot", required=True); b.add_argument("--root", required=True); b.add_argument("--key-file", required=True); b.add_argument("--source-state", default="stopped")
    r = sub.add_parser("restore"); r.add_argument("--binding", required=True); r.add_argument("--snapshot", required=True); r.add_argument("--target", required=True); r.add_argument("--root", required=True); r.add_argument("--key-file", required=True); r.add_argument("--explicit", action="store_true"); r.add_argument("--authorized", action="store_true")
    s = sub.add_parser("status"); s.add_argument("--storage-id", required=True); s.add_argument("--root", required=True); s.add_argument("--key-file", required=True)
    args = p.parse_args()
    try:
        if args.command == "candidate":
            result = contract.candidate(json.loads(pathlib.Path(args.rows).read_text()), args.enable)
            text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
            if args.output: pathlib.Path(args.output).write_text(text)
            print(text); return 0
        if args.command == "verify":
            candidate = json.loads(pathlib.Path(args.candidate).read_text())
            observation = json.loads(pathlib.Path(args.observation).read_text())
            if args.ready:
                ready = json.loads(pathlib.Path(args.ready).read_text())
            else:
                ready = verify.ready_from_observation(candidate, observation, args.storage_id)
                if ready is None:
                    result = {"publishable": False, "ready": None, "policy_observation": None,
                              "problems": ["cannot derive ready from candidate/observation"]}
                    text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
                    if args.output: pathlib.Path(args.output).write_text(text)
                    print(text); return 1
            result = verify.verify(candidate, ready, observation)
            text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
            if args.output: pathlib.Path(args.output).write_text(text)
            print(text); return 0 if result["publishable"] else 1
        key = pathlib.Path(args.key_file).read_bytes()
        vault = vault_mod.Vault(args.root, key)
        if args.command == "backup":
            print(json.dumps(vault.backup(json.loads(pathlib.Path(args.binding).read_text()), pathlib.Path(args.source), args.snapshot, args.source_state), indent=1)); return 0
        if args.command == "restore":
            print(json.dumps(vault.restore(json.loads(pathlib.Path(args.binding).read_text()), args.snapshot, pathlib.Path(args.target), args.explicit, args.authorized), indent=1)); return 0
        print(json.dumps(vault.status(args.storage_id), indent=1)); return 0
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)[:400]}, ensure_ascii=False)); return 1
if __name__ == "__main__": sys.exit(main())
