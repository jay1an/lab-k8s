#!/usr/bin/env python3
import argparse, json, pathlib, sys
try:
    from .contract import candidate
    from .verify import verify
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from contract import candidate
    from verify import verify

def main():
    p = argparse.ArgumentParser(description="Generate/verify static R49 exchange candidates")
    p.add_argument("--bindings", required=True)
    p.add_argument("--server", required=True)
    p.add_argument("--export-root", default="/exports/exchange")
    p.add_argument("--clients", nargs="+", required=True)
    p.add_argument("--namespace", default="coder-exchange")
    p.add_argument("--storage", default="1Gi")
    p.add_argument("--enable", action="store_true")
    p.add_argument("--evidence")
    p.add_argument("--output")
    args = p.parse_args()
    try:
        bindings = json.loads(pathlib.Path(args.bindings).read_text())
        result = candidate(bindings, args.server, args.export_root, args.namespace, args.clients, args.storage, args.enable)
        if args.evidence:
            evidence = json.loads(pathlib.Path(args.evidence).read_text())
            result["verification"] = verify(result, evidence)
        text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
        if args.output: pathlib.Path(args.output).write_text(text)
        print(text); return 0
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)[:400]})); return 1
if __name__ == "__main__": sys.exit(main())
