# R46 private paper archive (schema 2)

This directory is independent of the legacy `lab_papers_v1` receiver and Nextcloud app. It
consumes only complete queue batches, verifies every byte, publishes an immutable version, and
derives read-only receipts/events from verified archive bytes.

## Layout and contract

- Queue: `<queue-root>/<paperId>/v<version>/manifest.json`, `files/<relative>`, `READY`.
  `paperId` is 32 lowercase hex; `version` is a positive integer; `READY` is
  `sha256(raw manifest bytes) + "\n"`.
- Manifest: schema 2, paperId, version, number (`LAB-<first-year>-<sequence>`), archiveYear
  (Singapore first archive year, integer), owner/advisor/approvedBy person summaries
  (`uid,name,login`), approvedAt ISO-8601 with timezone, metadata object, non-empty files array
  of `{path,size,sha256}`. The submitter cannot approve their own owner UID.
- Number year must equal archiveYear; a paper's number and archiveYear are immutable across
  versions; a new version must be greater than the latest archived version. Later versions may
  use a newly assigned advisor UID and a different archive year's content, but keep the first
  archive year and number.
- Archive root (`--archive-root`, intended `<manifests>/lab-papers-v2`):
  - `by-year/<archiveYear>/<advisorUid>/<paperId>/v<version>/` contains the original relative
    file tree plus `_归档说明.txt`, `_归档元数据.json`, `_归档清单.txt` and the raw
    `manifest.json`; final batch files are 0440 and batch directory 0550.
  - `manifests/<paperId>/v<version>.json` (protected raw manifest),
    `events/<paperId>/v<version>.json`, `receipts/<paperId>/v<version>.json`,
    `index/<paperId>.json`, `numbers.json`, `failures/<paperId>/v<version>.json`,
    `staging/`, `.lock`.
  - Receipt fields: schema=2, paperId, version, number, manifestSha256, archivedAt, fileCount,
    totalBytes, status="archived". Receipts are read-only and never prove backup status.
  - The read-only view `/paper-receipts-v2/<paperId>/v<version>.json` is a deployment bind of
    `receipts/`.
- Empty directories under queue `files/` are preserved and listed in `_归档元数据.json`; manifest
  `files` remains the authorized file set. Reserved `_归档*` names and `manifest.json` cannot be
  used as user paths.
- Paths are NFC, casefold-collision checked, no traversal/backslash/NUL/control names; symlinks,
  hardlinks and special files are rejected. No personal/temporary path is derived from names.
- Archive inputs are never deleted or modified; queue remains W2-owned. Failed batches keep the
  queue and write a failure record; retry after fixing/replaying the same valid content is safe.

## Atomicity, idempotency and recovery

1. Validate READY, manifest, approval fields, number/year, duplicate number/version, paths,
   source tree, sizes and SHA-256 (streaming; no full-file read into memory).
2. Build and fsync a complete batch in `staging/` on the archive filesystem, then rename it to
   the version path under an exclusive lock. A crash/full disk leaves no receipt.
3. Verify the published batch; write protected manifest, event, receipt, index and number map
   atomically (temp+fsync+rename). Replaying identical content returns `idempotent` and repairs
   only missing derived files; different content for the same version or a duplicate number is
   refused; existing bytes are never overwritten.
4. Power-loss/interruption retry: file rename happens before receipt. `--rebuild-receipts`
   verifies every batch manifest/files and only then rebuilds missing derived receipt/event/index
   files. `--verify` verifies all protected manifests, batch bytes, receipts and fields.

### CLI

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
python3 -IB deploy/platform/nextcloud/paper_archive/cli.py --archive-root /tmp/archive --queue-root /tmp/queue --cycle
python3 -IB deploy/platform/nextcloud/paper_archive/cli.py --archive-root /tmp/archive --verify
python3 -IB deploy/platform/nextcloud/paper_archive/cli.py --archive-root /tmp/archive --rebuild-receipts
```

The module also supports standalone `python3 paper_archive/cli.py` (package fallback imports).

## Independent backup adapter

`backup.BackupAdapter` implements a separate backup root/state and restore drill:

- `backupStatus` remains `unverified` when the target is missing, the archive/backup failure
  domains are missing or equal, or both roots are on the same storage device (unless an explicit
  `--simulated` two-root drill is requested, which reports `simulated`, never production
  verified). Different directories alone do not establish independence.
- A successful snapshot copies the archive data/state (without staging/locks) to a separate
  snapshot, writes `backup-manifest.json` with per-file sizes/SHA-256, reads back all bytes, and
  records archive status and backup status separately in `<backup-root>/state.json`. Retained
  snapshots are configurable (`--retain`, default 7); only complete verified snapshots are
  rotated.
- Restore copies to a new target, verifies every file against the snapshot manifest, re-verifies
  the restored archive's manifests/receipts, then atomically renames the restored directory.
  It never modifies the live archive.
- Production deployment prerequisites: archive and backup on separately mounted/independent
  failure domains; backup service UID with only read on archive and write on its backup mount;
  read-only archive receipt bind for Nextcloud; a real encrypted backup target whose key is
  referenced by an opaque key reference (the adapter records the reference and requires a
  readable reference file, never stores/prints key material). The local adapter does not claim
  to encrypt by itself; use target encryption/key management and test restore. Key rotation,
  off-site retention and legal retention periods are deployment policy, not inferred here.
- Simulated dual-root tests use temporary directories on one machine and are explicitly not
  off-site/independent production evidence. No real NAS/backup target is asserted.

## Authorized bulk export

`export.export_versions(archive_root, [{paperId, version}, ...], new_output_dir)` verifies each
requested version/receipt first, then writes only those versions' file trees plus
`export-manifest.json` (per-file SHA-256/size) to a new temporary directory and atomically
publishes it. It accepts an explicit authorized version list, never a path or arbitrary file
selector; it refuses unarchived versions and existing output paths.

## Tests

```sh
python3 -IB -m unittest discover -s deploy/platform/nextcloud/paper_archive/tests -p 'test_*.py' -v
```

Covered: nested Chinese directories, empty directories, same filename in two papers, two
versions/advisor reassignment, duplicate number/version refusal, corrupt/symlink/traversal
inputs, interrupted publish/retry, concurrent processing/idempotence, receipt rebuild, backup
missing/same-domain/unverified and simulated restore byte identity, authorized export. The large
file test uses an 8 MiB file to keep local tests bounded; streaming is used (no whole-file
buffering). A real deployment may use much larger files; size/throughput still need field test.

## Second-round audit fixes

`verify_archive()` now cross-checks canonical batches, protected manifests, indexes, events and
receipts in both directions. It distinguishes an actually empty library (`checked=0, ok=true`)
from a batch missing its protected manifest (`checked>=1, ok=false`), verifies receipt schema,
status, number, paperId, version, file count, total bytes, manifest SHA-256 and UTC archivedAt
(including approval-time/upper-bound checks), and reports any orphan derived file. Backup treats
any verify problem as unverified. Missing/corrupt derived records are quarantined under
`quarantine/` with evidence retained; `--rebuild-receipts` first verifies the batch and only then
recreates derived records, preserving the earliest valid original archivedAt. Failure records
are read-only `failures/<paperId>/v<version>.json` with schema/status/code/message/reason/
manifestSha256/attempts/at/number/retryable; success from a retry removes that failure record.

### Failure record identity (R46-04)

`process_queue()` captures the verified raw manifest SHA-256, actual number and actual version
while the manifest is being validated; failures after READY/manifest identity checks (for
example attachment digest mismatch or duplicate-version content) write those values to
`failures/<paperId>/v<version>.json`. The error path never re-reads a later, changed manifest to
attribute an old error. If the manifest is missing, unparsable, identity-invalid or READY does
not match, the failure keeps `manifestSha256=null` and `number=null` rather than guessing.
`manifestSha256` is the SHA-256 of the original manifest bytes, not a later queue state. Repeat
failures increment `attempts`; correct content retried successfully removes the active failure
record and writes the normal receipt; a failure for version 2 is written only to v2 and does not
re-bind version 1. W2 must keep strict SHA matching.
