#!/usr/bin/env python3
"""CLI for the R46 paper archive (and optional backup/export/verify operations)."""
import argparse, json, pathlib, sys
try:
    from .archive import ArchiveStore
    from .backup import BackupAdapter
    from .export import export_versions
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from archive import ArchiveStore
    from backup import BackupAdapter
    from export import export_versions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue-root", help="queue root (nextcloud-data/lab_papers_v2/queue)")
    parser.add_argument("--archive-root", required=True, help="protected manifests/lab-papers-v2 root")
    parser.add_argument("--cycle", action="store_true", help="consume ready queue batches")
    parser.add_argument("--verify", action="store_true", help="verify protected archive batches/receipts")
    parser.add_argument("--rebuild-receipts", action="store_true", help="rebuild missing derived receipts/events")
    parser.add_argument("--export-list", help="JSON list of authorized {paperId,version} entries")
    parser.add_argument("--export-out", help="new temporary export directory")
    parser.add_argument("--backup-root")
    parser.add_argument("--archive-domain", default="")
    parser.add_argument("--backup-domain", default="")
    parser.add_argument("--simulated", action="store_true")
    parser.add_argument("--key-ref", default="")
    parser.add_argument("--restore-snapshot")
    parser.add_argument("--restore-target")
    parser.add_argument("--backup", action="store_true")
    args = parser.parse_args(argv)
    root = pathlib.Path(args.archive_root)
    try:
        if args.cycle:
            if not args.queue_root: raise SystemExit("--queue-root required with --cycle")
            print(json.dumps(ArchiveStore(args.queue_root, args.archive_root).process_queue(), ensure_ascii=False, indent=1))
        elif args.verify:
            result = ArchiveStore("", args.archive_root).verify_archive()
            print(json.dumps(result, ensure_ascii=False, indent=1)); return 0 if result["ok"] else 1
        elif args.rebuild_receipts:
            result = ArchiveStore("", args.archive_root).rebuild_receipts()
            print(json.dumps(result, ensure_ascii=False, indent=1)); return 0 if result["ok"] else 1
        elif args.export_list:
            versions = json.loads(pathlib.Path(args.export_list).read_text())
            print(json.dumps(export_versions(args.archive_root, versions, args.export_out), ensure_ascii=False, indent=1))
        elif args.backup:
            if not args.backup_root: raise SystemExit("--backup-root required with --backup")
            print(json.dumps(BackupAdapter(args.archive_root, args.backup_root, args.archive_domain, args.backup_domain,
                                           args.simulated, args.key_ref).backup(), ensure_ascii=False, indent=1))
        elif args.restore_snapshot:
            if not args.restore_target: raise SystemExit("--restore-target required")
            print(json.dumps(BackupAdapter(args.archive_root, args.backup_root or args.archive_root, args.archive_domain,
                                           args.backup_domain, args.simulated, args.key_ref).restore(args.restore_snapshot, args.restore_target), indent=1))
        else:
            parser.print_help(); return 2
        return 0
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)[:400]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
