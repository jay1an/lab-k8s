package store

import (
	"context"
	"math"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// Storage IDs must fit both PostgreSQL integer columns and the experiment
// disk binding. The anonymous NFS identity is never assigned to a member.
func validStorageID(id int) bool { return id >= 10000 && id != 65534 && id < math.MaxInt32 }
func validProjectID(id int) bool { return id >= 100000 && id <= math.MaxInt32 }

func identityConflict() error {
	return model.NewError(model.CodeConflict, "the requested storage identity is unavailable").
		WithDetail("reason", "storage_identity_conflict")
}

// The caller holds the subject row. A UID or GID may also be in a legacy
// Home, on another storage backend, or in a different column. Their unique
// indexes alone cannot protect these cross-table reservations. Acquire the
// numbers in order, then take a fresh READ COMMITTED snapshot. This also
// serializes a manual registration with the automatic student allocator.
func storageIdentityAvailable(ctx context.Context, tx pgx.Tx, owner uuid.UUID, uid, gid int) (bool, error) {
	if !validStorageID(uid) || !validStorageID(gid) {
		return false, model.NewError(model.CodeValidationFailed, "invalid storage UID or GID")
	}
	const posixLockNamespace = 0x504F5349 // POSI in the two-int advisory lock space
	lo, hi := min(uid, gid), max(uid, gid)
	for _, n := range []int{lo, hi} {
		if _, err := tx.Exec(ctx, `SELECT pg_advisory_xact_lock($1::int,$2::int)`, posixLockNamespace, n); err != nil {
			return false, err
		}
		if lo == hi {
			break
		}
	}
	var available bool
	err := tx.QueryRow(ctx, `WITH bindings(member,uid,gid) AS (
			SELECT owner_id,uid,gid FROM home_identities
			UNION ALL SELECT coder_user_id,uid,gid FROM homes
			UNION ALL SELECT owner_id,uid,gid FROM ssd_identities
			UNION ALL SELECT coder_user_id,posix_uid,NULL::integer FROM exchange_bindings
		)
		SELECT NOT EXISTS(SELECT FROM bindings WHERE
			(member<>$1 AND (uid IN ($2,$3) OR gid IN ($2,$3)))
			OR (member=$1 AND (uid<>$2 OR gid<>$3)))`, owner, uid, gid).Scan(&available)
	return available, err
}
