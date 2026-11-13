"""Allocation of immutable POSIX and project identities.

The registry is the allocation record: identities are never reused, never
reassigned and never deleted. A candidate project ID must also be unused on the
filesystem (all limits and usage zero) before it can be reserved.
"""
import grp
import pwd

UID_START = 10000
UID_END = 2147483647
RESERVED_UIDS = {65534}

PROJECT_START = 100000
PROJECT_END = 2147483647

ZERO = dict.fromkeys(("blocks", "softBlocks", "inodes", "softInodes", "bytesUsed", "inodesUsed"), 0)


def _taken(users, key):
    return {user[key] for user in users.values()}


def posix_identity_free(uid):
    for lookup in (pwd.getpwuid, grp.getgrgid):
        try:
            lookup(uid)
        except KeyError:
            continue
        return False
    return True


def allocate_uid(users):
    used = _taken(users, "uid") | RESERVED_UIDS
    candidate = UID_START
    while candidate <= UID_END:
        if candidate not in used and posix_identity_free(candidate):
            return candidate
        candidate += 1
    raise ValueError("no free POSIX identity in the accepted range")


def allocate_project(users, backend):
    used = _taken(users, "project_id")
    candidate = PROJECT_START
    while candidate <= PROJECT_END:
        if candidate not in used and backend.quota(candidate) == ZERO:
            return candidate
        candidate += 1
    raise ValueError("no free project ID in the accepted range")
