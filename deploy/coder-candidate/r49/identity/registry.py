"""Offline account-to-storage binding registry for the R49 exchange contract.

The registry is deliberately independent of Lab/Coder/Nextcloud APIs.  It
accepts only synthetic, explicitly trusted evidence and emits the minimal
binding contract used by W1 and W3.  It never emits filesystem paths or
credentials.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
import secrets
import sqlite3
import threading
import uuid
from typing import Any, Iterable, Mapping, Optional

STORAGE_RE = re.compile(r"^[0-9a-f]{32}$")
CODER_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
NC_UID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
POSIX_MIN = 1000
POSIX_MAX = 2147483646


class RegistryError(Exception):
    code = "registry_error"


class InvalidEvidence(RegistryError):
    code = "invalid_evidence"


class UntrustedEvidence(RegistryError):
    code = "untrusted_evidence"


class MissingIdentity(InvalidEvidence):
    code = "missing_identity"


class BindingConflict(RegistryError):
    code = "binding_conflict"


class BindingNotFound(RegistryError):
    code = "binding_not_found"


class IdentityInactive(RegistryError):
    code = "identity_inactive"


class SubjectLinkError(RegistryError):
    code = "subject_link_required"


class AuthorizationDenied(RegistryError):
    code = "authorization_denied"


@dataclass(frozen=True)
class SubjectLinkEvidence:
    """Explicit trusted statement that two OIDC subjects are the same person.

    Different client subject strings are never linked by display name, login or
    email.  Only a trusted attester can add this explicit evidence.
    """
    issuer: str
    left_subject: str
    right_subject: str
    attester: str


@dataclass(frozen=True)
class BindingEvidence:
    """Synthetic trusted evidence for one account/storage binding.

    `issuer` + `subject` is the OIDC identity key.  `coder_uuid`, `nc_uid`,
    `posix_uid` and `storage_id` are independent durable identifiers.  The
    optional name/login/email fields are display-only and never used to infer
    identity.
    """
    issuer: str
    subject: str
    coder_uuid: str
    nc_uid: str
    posix_uid: int
    storage_id: Optional[str] = None
    attester: str = ""
    active: bool = True
    group_present: bool = True
    workspaces: tuple[str, ...] = ()
    client_subjects: Mapping[str, str] = field(default_factory=dict)
    name: str = ""
    login: str = ""
    email: str = ""


@dataclass(frozen=True)
class Binding:
    storage_id: str
    coder_uuid: str
    nc_uid: str
    posix_uid: int
    enabled: bool
    generation: int

    def contract_dict(self) -> dict[str, Any]:
        """The exact minimal contract shared with W1/W3 (no paths/secrets)."""
        return {
            "storage_id": self.storage_id,
            "coder_uuid": self.coder_uuid,
            "nc_uid": self.nc_uid,
            "posix_uid": self.posix_uid,
            "enabled": self.enabled,
            "generation": self.generation,
        }


@dataclass(frozen=True)
class Authorization:
    """A server-side check result; no path or key is exposed to clients."""
    grant_id: str
    storage_id: str
    workspace_id: str
    generation: int
    operation: str

    def contract_dict(self) -> dict[str, Any]:
        return {
            "grant_id": self.grant_id,
            "storage_id": self.storage_id,
            "workspace_id": self.workspace_id,
            "generation": self.generation,
            "operation": self.operation,
        }


class Registry:
    """SQLite-backed registry.  One database path per isolated test/deployment."""

    def __init__(self, path: str, trusted_attesters: Iterable[str], restore_attesters: Optional[Iterable[str]] = None):
        self.path = path
        self.trusted_attesters = frozenset(trusted_attesters)
        self.restore_attesters = frozenset(restore_attesters) if restore_attesters is not None else self.trusted_attesters
        if not self.trusted_attesters:
            raise ValueError("at least one trusted attester is required")
        self._local = threading.local()
        self._write_lock = threading.RLock()
        conn = self._conn()
        conn.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS bindings (
                storage_id TEXT PRIMARY KEY,
                issuer TEXT NOT NULL,
                subject TEXT NOT NULL,
                coder_uuid TEXT NOT NULL UNIQUE,
                nc_uid TEXT NOT NULL UNIQUE,
                posix_uid INTEGER NOT NULL UNIQUE,
                enabled INTEGER NOT NULL,
                identity_active INTEGER NOT NULL DEFAULT 1,
                group_present INTEGER NOT NULL DEFAULT 1,
                manual_revoked INTEGER NOT NULL DEFAULT 0,
                generation INTEGER NOT NULL,
                attester TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (issuer, subject)
            );
            CREATE TABLE IF NOT EXISTS workspaces (
                storage_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL UNIQUE,
                enabled INTEGER NOT NULL,
                generation INTEGER NOT NULL,
                PRIMARY KEY (storage_id, workspace_id),
                FOREIGN KEY (storage_id) REFERENCES bindings(storage_id)
            );
            CREATE TABLE IF NOT EXISTS subject_links (
                issuer TEXT NOT NULL,
                left_subject TEXT NOT NULL,
                right_subject TEXT NOT NULL,
                attester TEXT NOT NULL,
                PRIMARY KEY (issuer, left_subject, right_subject)
            );
            """
        )
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bindings)")}
        added = []
        for name, ddl in (
            ("identity_active", "INTEGER NOT NULL DEFAULT 1"),
            ("group_present", "INTEGER NOT NULL DEFAULT 1"),
            ("manual_revoked", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if name not in cols:
                conn.execute(f"ALTER TABLE bindings ADD COLUMN {name} {ddl}")
                added.append(name)
        if "manual_revoked" in added:
            conn.execute("UPDATE bindings SET manual_revoked=CASE WHEN enabled=0 THEN 1 ELSE 0 END")
        conn.commit()

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return conn

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    def _check_attester(self, attester: str, actor: str = "") -> None:
        if attester not in self.trusted_attesters:
            raise UntrustedEvidence("evidence attester is not trusted")
        if actor and actor not in self.trusted_attesters:
            raise UntrustedEvidence("operator is not trusted")

    def _validate_evidence(self, ev: BindingEvidence) -> None:
        if not isinstance(ev, BindingEvidence):
            raise InvalidEvidence("BindingEvidence required")
        required = ("issuer", "subject", "coder_uuid", "nc_uid", "attester")
        for key in required:
            value = getattr(ev, key, "")
            if not isinstance(value, str) or not value.strip():
                raise MissingIdentity(f"missing trusted identity field: {key}")
        if isinstance(ev.posix_uid, bool) or not isinstance(ev.posix_uid, int) or ev.posix_uid < POSIX_MIN or ev.posix_uid > POSIX_MAX:
            raise InvalidEvidence("posix_uid must be an ordinary non-root UID in 1000..2147483646")
        if not isinstance(ev.coder_uuid, str) or not CODER_UUID_RE.fullmatch(ev.coder_uuid):
            raise InvalidEvidence("coder_uuid must be a canonical lowercase UUID")
        if not isinstance(ev.nc_uid, str) or not NC_UID_RE.fullmatch(ev.nc_uid):
            raise InvalidEvidence("nc_uid is not a valid Nextcloud UID")
        if ev.storage_id is not None and not STORAGE_RE.fullmatch(ev.storage_id):
            raise InvalidEvidence("storage_id must be 32 lowercase hex")
        for ws in ev.workspaces:
            if not isinstance(ws, str) or not ws.strip() or "\x00" in ws or "/" in ws or "\\" in ws:
                raise InvalidEvidence("workspace id is invalid")
        if not isinstance(ev.active, bool) or not isinstance(ev.group_present, bool):
            raise InvalidEvidence("active and group_present must be strict booleans")
        if not ev.active or not ev.group_present:
            raise IdentityInactive("identity must be active and in the required group")
        if not ev.attester:
            raise MissingIdentity("missing trusted attester")

    def record_subject_link(self, evidence: SubjectLinkEvidence) -> None:
        """Explicitly link two client subjects; only trusted evidence is accepted."""
        if not isinstance(evidence, SubjectLinkEvidence):
            raise InvalidEvidence("SubjectLinkEvidence required")
        for value in (evidence.issuer, evidence.left_subject, evidence.right_subject, evidence.attester):
            if not isinstance(value, str) or not value.strip():
                raise MissingIdentity("missing subject-link evidence field")
        self._check_attester(evidence.attester)
        if evidence.left_subject == evidence.right_subject:
            return
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(
                "INSERT OR IGNORE INTO subject_links(issuer,left_subject,right_subject,attester) VALUES(?,?,?,?)",
                (evidence.issuer, evidence.left_subject, evidence.right_subject, evidence.attester),
            )
            conn.execute(
                "INSERT OR IGNORE INTO subject_links(issuer,left_subject,right_subject,attester) VALUES(?,?,?,?)",
                (evidence.issuer, evidence.right_subject, evidence.left_subject, evidence.attester),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def _subjects_match(self, conn: sqlite3.Connection, issuer: str, canonical: str, other: str) -> bool:
        if canonical == other:
            return True
        row = conn.execute(
            "SELECT 1 FROM subject_links WHERE issuer=? AND left_subject=? AND right_subject=?",
            (issuer, canonical, other),
        ).fetchone()
        return row is not None

    def _validate_client_subjects(self, conn: sqlite3.Connection, ev: BindingEvidence) -> None:
        for client, subject in (ev.client_subjects or {}).items():
            if not isinstance(client, str) or not client.strip() or not isinstance(subject, str) or not subject.strip():
                raise MissingIdentity("invalid client subject evidence")
            if not self._subjects_match(conn, ev.issuer, ev.subject, subject):
                raise SubjectLinkError(
                    f"client {client} subject cannot be directly correlated; explicit trusted link required"
                )

    def register(self, evidence: BindingEvidence) -> Binding:
        with self._write_lock:
            return self._register_locked(evidence)

    def _register_locked(self, evidence: BindingEvidence) -> Binding:
        """Register one binding.  Exact duplicate calls are idempotent.

        All unique identity fields and storage_id are checked in one immediate
        transaction, so concurrent duplicate registration cannot create two
        bindings.
        """
        self._validate_evidence(evidence)
        self._check_attester(evidence.attester)
        storage_id = evidence.storage_id or secrets.token_hex(16)
        if not STORAGE_RE.fullmatch(storage_id):
            raise InvalidEvidence("generated storage_id is invalid")
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            self._validate_client_subjects(conn, evidence)
            existing = conn.execute("SELECT * FROM bindings WHERE issuer=? AND subject=?", (evidence.issuer, evidence.subject)).fetchone()
            if existing is not None:
                same = (
                    existing["storage_id"] == storage_id
                    and existing["coder_uuid"] == evidence.coder_uuid
                    and existing["nc_uid"] == evidence.nc_uid
                    and int(existing["posix_uid"]) == evidence.posix_uid
                )
                if not same:
                    raise BindingConflict("issuer+subject already has a different binding")
                if int(existing["enabled"]) == 0:
                    raise IdentityInactive("existing binding is disabled; reactivate explicitly")
                conn.commit()
                return self._binding(existing)
            for column, value, label in (
                ("storage_id", storage_id, "storage_id"),
                ("coder_uuid", evidence.coder_uuid, "coder_uuid"),
                ("nc_uid", evidence.nc_uid, "nc_uid"),
                ("posix_uid", evidence.posix_uid, "posix_uid"),
            ):
                if conn.execute(f"SELECT 1 FROM bindings WHERE {column}=?", (value,)).fetchone():
                    raise BindingConflict(f"{label} is already bound")
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO bindings(storage_id,issuer,subject,coder_uuid,nc_uid,posix_uid,enabled,identity_active,group_present,manual_revoked,generation,attester,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (storage_id, evidence.issuer, evidence.subject, evidence.coder_uuid, evidence.nc_uid, evidence.posix_uid, 1, 1, 1, 0, 1, evidence.attester, now, now),
            )
            for ws in evidence.workspaces:
                if conn.execute("SELECT 1 FROM workspaces WHERE workspace_id=?", (ws,)).fetchone():
                    raise BindingConflict("workspace is already bound")
                conn.execute(
                    "INSERT INTO workspaces(storage_id,workspace_id,enabled,generation) VALUES(?,?,?,?)",
                    (storage_id, ws, 1, 1),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM bindings WHERE storage_id=?", (storage_id,)).fetchone()
            return self._binding(row)
        except RegistryError:
            conn.rollback()
            raise
        except sqlite3.IntegrityError:
            conn.rollback()
            raise BindingConflict("concurrent or duplicate binding conflict")
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def _binding(row: sqlite3.Row) -> Binding:
        return Binding(
            storage_id=row["storage_id"],
            coder_uuid=row["coder_uuid"],
            nc_uid=row["nc_uid"],
            posix_uid=int(row["posix_uid"]),
            enabled=bool(row["enabled"]),
            generation=int(row["generation"]),
        )

    def get(self, storage_id: str) -> Optional[Binding]:
        if not STORAGE_RE.fullmatch(str(storage_id)):
            return None
        row = self._conn().execute("SELECT * FROM bindings WHERE storage_id=?", (storage_id,)).fetchone()
        return self._binding(row) if row else None

    def get_by_subject(self, issuer: str, subject: str) -> Optional[Binding]:
        if not issuer or not subject:
            return None
        row = self._conn().execute("SELECT * FROM bindings WHERE issuer=? AND subject=?", (issuer, subject)).fetchone()
        return self._binding(row) if row else None

    def _change_flag_locked(self, conn: sqlite3.Connection, storage_id: str, column: str, value: int, actor: str) -> Binding:
        if column not in ("identity_active", "group_present", "manual_revoked"):
            raise InvalidEvidence("unknown binding flag")
        row = conn.execute("SELECT * FROM bindings WHERE storage_id=?", (storage_id,)).fetchone()
        if row is None:
            raise BindingNotFound("binding not found")
        self._check_attester(actor)
        generation = int(row["generation"]) + 1
        active = int(row["identity_active"])
        group = int(row["group_present"])
        manual = int(row["manual_revoked"])
        if column == "identity_active": active = 1 if value else 0
        elif column == "group_present": group = 1 if value else 0
        else: manual = 1 if value else 0
        enabled = 1 if (active and group and not manual) else 0
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE bindings SET identity_active=?, group_present=?, manual_revoked=?, enabled=?, generation=?, updated_at=? WHERE storage_id=?",
            (active, group, manual, enabled, generation, now, storage_id),
        )
        conn.execute("UPDATE workspaces SET enabled=?, generation=? WHERE storage_id=?", (enabled, generation, storage_id))
        conn.commit()
        return self._binding(conn.execute("SELECT * FROM bindings WHERE storage_id=?", (storage_id,)).fetchone())

    def set_membership(self, issuer: str, subject: str, present: bool, attester: str) -> Binding:
        if not isinstance(present, bool):
            raise InvalidEvidence("group_present must be a strict boolean")
        return self._change_identity_flag(issuer, subject, "group_present", present, attester)

    def set_active(self, issuer: str, subject: str, active: bool, attester: str) -> Binding:
        if not isinstance(active, bool):
            raise InvalidEvidence("active must be a strict boolean")
        return self._change_identity_flag(issuer, subject, "identity_active", active, attester)

    def _change_identity_flag(self, issuer: str, subject: str, column: str, value: bool, attester: str) -> Binding:
        self._check_attester(attester)
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT storage_id FROM bindings WHERE issuer=? AND subject=?", (issuer, subject)).fetchone()
            if row is None:
                raise BindingNotFound("binding not found")
            return self._change_flag_locked(conn, row["storage_id"], column, 1 if value else 0, attester)
        except RegistryError:
            conn.rollback()
            raise

    def revoke(self, storage_id: str, attester: str, reason: str = "") -> Binding:
        if not isinstance(reason, str):
            raise InvalidEvidence("reason must be text")
        self._check_attester(attester)
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            return self._change_flag_locked(conn, storage_id, "manual_revoked", 1, attester)
        except RegistryError:
            conn.rollback()
            raise

    def enable(self, storage_id: str, attester: str) -> Binding:
        """Explicitly clear only the manual revocation flag.

        Identity-active and group-presence remain independent; all three must be
        true before the binding or its workspaces become enabled.
        """
        self._check_attester(attester)
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            return self._change_flag_locked(conn, storage_id, "manual_revoked", 0, attester)
        except RegistryError:
            conn.rollback()
            raise

    def restore(self, storage_id: str, attester: str) -> Binding:
        """Explicit recovery: active + in-group + manual revocation cleared atomically."""
        if attester not in self.restore_attesters:
            raise UntrustedEvidence("explicit restore attester is not authorized")
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM bindings WHERE storage_id=?", (storage_id,)).fetchone()
            if row is None:
                raise BindingNotFound("binding not found")
            generation = int(row["generation"]) + 1
            now = datetime.now(timezone.utc).isoformat()
            conn.execute("UPDATE bindings SET identity_active=1,group_present=1,manual_revoked=0,enabled=1,generation=?,updated_at=? WHERE storage_id=?", (generation, now, storage_id))
            conn.execute("UPDATE workspaces SET enabled=1,generation=? WHERE storage_id=?", (generation, storage_id))
            conn.commit()
            return self._binding(conn.execute("SELECT * FROM bindings WHERE storage_id=?", (storage_id,)).fetchone())
        except RegistryError:
            conn.rollback()
            raise

    def authorize(self, storage_id: str, workspace_id: str, generation: int, operation: str = "mount") -> Authorization:
        """Authorize one workspace at the current generation.  No path/key is returned."""
        if not isinstance(generation, int) or generation < 1:
            raise AuthorizationDenied("invalid generation")
        if not isinstance(workspace_id, str) or not workspace_id or "\x00" in workspace_id:
            raise AuthorizationDenied("invalid workspace")
        if not isinstance(operation, str) or not operation or "\x00" in operation:
            raise AuthorizationDenied("invalid operation")
        conn = self._conn()
        row = conn.execute("SELECT * FROM bindings WHERE storage_id=?", (storage_id,)).fetchone()
        if row is None or int(row["enabled"]) != 1:
            raise AuthorizationDenied("binding is missing or disabled")
        if int(row["generation"]) != generation:
            raise AuthorizationDenied("authorization generation is stale")
        ws = conn.execute("SELECT * FROM workspaces WHERE storage_id=? AND workspace_id=?", (storage_id, workspace_id)).fetchone()
        if ws is None or int(ws["enabled"]) != 1 or int(ws["generation"]) != generation:
            raise AuthorizationDenied("workspace is missing or disabled")
        return Authorization(secrets.token_hex(16), storage_id, workspace_id, generation, operation)

    def validate_authorization(self, auth: Authorization) -> bool:
        """Replay-safe check: old grants fail after revoke/disable/generation change."""
        try:
            self.authorize(auth.storage_id, auth.workspace_id, auth.generation, auth.operation)
            return True
        except AuthorizationDenied:
            return False

    def export_bindings(self, include_disabled: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM bindings" + ("" if include_disabled else " WHERE enabled=1") + " ORDER BY storage_id"
        return [self._binding(row).contract_dict() for row in self._conn().execute(query)]

    def mount_revocation_plan(self) -> list[dict[str, Any]]:
        """Minimal plan for W1/W3 to unmount active and rejected workspaces."""
        conn = self._conn()
        out = []
        rows = conn.execute("SELECT * FROM bindings WHERE enabled=0 ORDER BY storage_id").fetchall()
        for row in rows:
            workspaces = [r["workspace_id"] for r in conn.execute("SELECT workspace_id FROM workspaces WHERE storage_id=? ORDER BY workspace_id", (row["storage_id"],))]
            out.append({"storage_id": row["storage_id"], "generation": int(row["generation"]), "workspaces": workspaces, "action": "unmount"})
        return out

    def workspaces(self, storage_id: str) -> list[str]:
        return [r["workspace_id"] for r in self._conn().execute("SELECT workspace_id FROM workspaces WHERE storage_id=? ORDER BY workspace_id", (storage_id,))]

    def snapshot(self, include_disabled: bool = False) -> dict[str, Any]:
        return {"bindings": self.export_bindings(include_disabled=include_disabled), "revocations": self.mount_revocation_plan()}


def refusal_reason(error: Exception) -> dict[str, str]:
    """Stable machine-readable refusal without paths, keys, names or emails."""
    code = getattr(error, "code", "registry_error")
    return {"error": {"code": code}}


def validate_minimal_binding(value: Mapping[str, Any]) -> bool:
    """Check the W1/W3 minimal contract, rejecting any extra path/secret fields."""
    required = {"storage_id", "coder_uuid", "nc_uid", "posix_uid", "enabled", "generation"}
    if set(value) != required:
        return False
    return (
        isinstance(value["storage_id"], str) and bool(STORAGE_RE.fullmatch(value["storage_id"]))
        and isinstance(value["coder_uuid"], str) and bool(CODER_UUID_RE.fullmatch(value["coder_uuid"]))
        and isinstance(value["nc_uid"], str) and bool(NC_UID_RE.fullmatch(value["nc_uid"]))
        and isinstance(value["posix_uid"], int) and not isinstance(value["posix_uid"], bool) and POSIX_MIN <= value["posix_uid"] <= POSIX_MAX
        and isinstance(value["enabled"], bool)
        and isinstance(value["generation"], int) and not isinstance(value["generation"], bool) and value["generation"] > 0
    )
