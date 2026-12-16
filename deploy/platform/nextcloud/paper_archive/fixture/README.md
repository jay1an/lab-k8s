# W2 handoff fixture

`manifest.example.json` is a schema-2 shape example with placeholder/synthetic values only.
W2 must generate the real manifest from the approved revision, fill exact `owner`, `advisor`,
`approvedBy`, `approvedAt`, `metadata`, `number`, `archiveYear`, and per-file size/SHA-256, put
all files under `files/`, and write `READY` as the lowercase SHA-256 of the raw manifest bytes
plus newline. Do not use placeholder identities or hashes in production. No credentials, user
data or real paper content are included here.

`receipt.example.json` shows the exact schema-2 receipt fields, including UTC `archivedAt`
using microseconds and `+00:00`; W2 owns reading both this form and normalized whole-second `Z`.
`failure.example.json` shows the read-only failure record shape; failure records are not
receipts and are cleared only after a successful retry from verified bytes.
