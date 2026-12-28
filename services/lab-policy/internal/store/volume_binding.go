package store

import (
	"context"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

func canonicalClaimUID(raw string) bool {
	id, err := uuid.Parse(raw)
	return err == nil && id != uuid.Nil && id.String() == raw
}

func validExchangeVolume(pvc, handle string) bool {
	return canonicalClaimUID(pvc) && handle == "pvc-"+pvc
}

func volumeConflict() error {
	return model.NewError(model.CodeConflict, "volume does not match the original disk binding").
		WithDetail("reason", "volume_binding_conflict")
}

// A Home and an exchange disk are distinct even if they belong to one member.
// Caller holds the owner's row or exchange lock. Serialize both identifiers
// across those two paths. Always take the PVC lock first, then the volume lock,
// then read a fresh snapshot. An imported Home can have a static PV name.
func checkVolumeOwner(ctx context.Context, tx pgx.Tx, binding, pvc, volume string) error {
	const claimLock = 0x505643 // PVC
	const volumeLock = 0x5056  // PV
	if pvc != "" {
		if _, err := tx.Exec(ctx, `SELECT pg_advisory_xact_lock($1,hashtext($2))`, claimLock, pvc); err != nil {
			return err
		}
	}
	if volume != "" {
		if _, err := tx.Exec(ctx, `SELECT pg_advisory_xact_lock($1,hashtext($2))`, volumeLock, volume); err != nil {
			return err
		}
	}
	var occupied bool
	err := tx.QueryRow(ctx, `WITH disks(binding,pvc,volume) AS (
        SELECT 'home/'||coder_user_id::text,init_pvc_uid,volume_name FROM homes
        UNION ALL SELECT 'exchange/'||storage_id,pvc_uid,volume_handle FROM exchange_bindings
        UNION ALL SELECT 'exchange/'||storage_id,pvc_uid::text,volume_handle FROM student_exchange_volumes
    ) SELECT EXISTS(SELECT FROM disks WHERE binding<>$1
        AND (($2<>'' AND pvc=$2) OR ($3<>'' AND volume=$3)))`, binding, pvc, volume).Scan(&occupied)
	if err != nil {
		return err
	}
	if occupied {
		return volumeConflict()
	}
	return nil
}

// A new disk first supplies a PVC UID at initialization. Confirmation
// provides both identifiers. A static migration reserves its PV name before
// a PVC exists. Recheck at every change, including restoration of a source.
func checkHomeVolume(ctx context.Context, tx pgx.Tx, owner uuid.UUID, pvc, volume string) error {
	return checkVolumeOwner(ctx, tx, "home/"+owner.String(), pvc, volume)
}

// Revocation hides an exchange binding from consumers but must not forget
// the member's files. Both the original import flow and the student worker
// retain the first confirmed disk. A retry must match all three columns.
func retainExchangeVolume(ctx context.Context, tx pgx.Tx, storageID, pvc, handle string) error {
	if !validExchangeVolume(pvc, handle) {
		return volumeConflict()
	}
	if err := checkVolumeOwner(ctx, tx, "exchange/"+storageID, pvc, handle); err != nil {
		return err
	}
	tag, err := tx.Exec(ctx, `INSERT INTO student_exchange_volumes(storage_id,pvc_uid,volume_handle)
        VALUES ($1,$2,$3) ON CONFLICT DO NOTHING`, storageID, pvc, handle)
	if err != nil || tag.RowsAffected() == 1 {
		return err
	}
	var replay bool
	err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT FROM student_exchange_volumes
        WHERE storage_id=$1 AND pvc_uid=$2 AND volume_handle=$3)`, storageID, pvc, handle).Scan(&replay)
	if err != nil {
		return err
	}
	if !replay {
		return volumeConflict()
	}
	return nil
}
