#!/usr/bin/env python3
"""R50 exchange Longhorn candidate/observation and encrypted backup CLI (no production access)."""
import argparse, json, pathlib, sys
try:
    from . import contract, verify, vault as vault_mod, bootstrap, execution
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import contract, verify, bootstrap, execution
    import vault as vault_mod

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    g = sub.add_parser("candidate"); g.add_argument("--rows", required=True); g.add_argument("--enable", action="store_true"); g.add_argument("--output")
    v = sub.add_parser("verify"); v.add_argument("--candidate", required=True); v.add_argument("--ready"); v.add_argument("--observation", required=True); v.add_argument("--storage-id"); v.add_argument("--output")
    b = sub.add_parser("backup"); b.add_argument("--enable", action="store_true"); b.add_argument("--binding", required=True); b.add_argument("--source", required=True); b.add_argument("--snapshot"); b.add_argument("--root", required=True); b.add_argument("--key-file", required=True); b.add_argument("--state-file", required=True); b.add_argument("--anchor", required=True)
    r = sub.add_parser("restore"); r.add_argument("--binding", required=True); r.add_argument("--snapshot", required=True); r.add_argument("--target", required=True); r.add_argument("--root", required=True); r.add_argument("--key-file", required=True); r.add_argument("--original-volume", required=True); r.add_argument("--anchor", required=True); r.add_argument("--explicit", action="store_true"); r.add_argument("--authorized", action="store_true")
    s = sub.add_parser("status"); s.add_argument("--storage-id", required=True); s.add_argument("--root", required=True); s.add_argument("--key-file", required=True)
    bp = sub.add_parser("bootstrap-plan"); bp.add_argument("--candidate", required=True); bp.add_argument("--row", required=True); bp.add_argument("--observation", required=True); bp.add_argument("--image", required=True); bp.add_argument("--output")
    bi = sub.add_parser("bootstrap-init"); bi.add_argument("--root", required=True); bi.add_argument("--uid", type=int, required=True); bi.add_argument("--gid", type=int, required=True); bi.add_argument("--storage-id", default=""); bi.add_argument("--coder-uuid", default=""); bi.add_argument("--pvc-uid", default=""); bi.add_argument("--volume-handle", default=""); bi.add_argument("--generation", type=int); bi.add_argument("--output")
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
        if args.command == "bootstrap-plan":
            plan = bootstrap.pod_plan(json.loads(pathlib.Path(args.row).read_text()),
                                      json.loads(pathlib.Path(args.candidate).read_text()),
                                      json.loads(pathlib.Path(args.observation).read_text()), args.image)
            text = json.dumps(plan, ensure_ascii=False, indent=1) + "\n"
            if args.output: pathlib.Path(args.output).write_text(text)
            print(text); return 0
        if args.command == "bootstrap-init":
            evidence = bootstrap.initialize(args.root, args.uid, args.gid, args.storage_id, args.coder_uuid,
                                            args.pvc_uid, args.volume_handle, args.generation, enforce_process=True)
            text = json.dumps(evidence, ensure_ascii=False, indent=1) + "\n"
            if args.output: pathlib.Path(args.output).write_text(text)
            print(text); return 0
        if args.command == "backup":
            if not args.enable:
                print(json.dumps({"executed": False, "reason": "backup entry disabled by default"})); return 1
            binding = json.loads(pathlib.Path(args.binding).read_text())
            state = json.loads(pathlib.Path(args.state_file).read_text())
            anchor = json.loads(pathlib.Path(args.anchor).read_text())
            print(json.dumps(execution.backup_once(binding, pathlib.Path(args.source), args.snapshot, args.root,
                                                   args.key_file, state, enabled=args.enable, anchor=anchor), indent=1)); return 0
        if args.command == "restore":
            print(json.dumps(execution.restore_isolated(json.loads(pathlib.Path(args.binding).read_text()),
                                                        args.snapshot, args.root, args.key_file, pathlib.Path(args.target),
                                                        args.original_volume, args.explicit, args.authorized,
                                                        json.loads(pathlib.Path(args.anchor).read_text())), indent=1)); return 0
        vault = vault_mod.Vault(args.root, execution.read_key(args.key_file))
        print(json.dumps(vault.status(args.storage_id), indent=1)); return 0
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)[:400]}, ensure_ascii=False)); return 1
if __name__ == "__main__": sys.exit(main())
