package store

import (
	"context"
	"errors"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

const ExchangeCapacityBytes = int64(10737418240)
const ExchangeStorageClass = "lab-exchange-longhorn"

var (
	exchangeStorageRE = regexp.MustCompile(`^[0-9a-f]{32}$`)
	exchangeUUIDRE    = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
	exchangeNCUIDRE   = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`)
)

type ExchangeBinding struct {
	StorageID  string    `json:"storage_id"`
	CoderUUID  uuid.UUID `json:"coder_uuid"`
	NCUID      string    `json:"nc_uid"`
	PosixUID   int       `json:"posix_uid"`
	Enabled    bool      `json:"enabled"`
	Generation int64     `json:"generation"`
}

type ExchangeProjection struct {
	StorageID     string `json:"storage_id"`
	Claim         string `json:"claim"`
	PosixUID      int    `json:"posix_uid"`
	CapacityBytes int64  `json:"capacity_bytes"`
	Generation    int64  `json:"generation"`
	Phase         string `json:"phase"`
	PVCUID        string `json:"pvc_uid"`
	VolumeHandle  string `json:"volume_handle"`
	// FullAccountDisabled is the explicit inverse of the trusted identity_active
	// flag. It is false when the fact is absent/unbound; never infer it from
	// phase, group removal or manual exchange revocation.
	FullAccountDisabled bool `json:"full_account_disabled"`
}

type ExchangeRecord struct {
	ExchangeBinding
	Issuer         string
	Subject        string
	Claim          string
	Namespace      string
	Phase          string
	PVCUID         string
	VolumeHandle   string
	IdentityActive bool
	GroupPresent   bool
	ManualRevoked  bool
	Revision       int64
}

type ExchangeImportInput struct {
	Issuer             string
	Subject            string
	StorageID          string
	CoderUUID          string
	NCUID              string
	PosixUID           int
	Active             *bool
	GroupPresent       *bool
	ExpectedGeneration *int64
}

type ExchangeObservation struct {
	StorageID     string
	CoderUUID     string
	Namespace     string
	Claim         string
	PosixUID      int
	CapacityBytes int64
	Generation    int64
	PVCUID        string
	VolumeHandle  string
}

func exchangeClaim(storageID string) string { return "exchange-" + storageID }

func validateExchangeIdentity(issuer, subject, storageID, coderUUID, ncUID string, posix int) (uuid.UUID, error) {
	if strings.TrimSpace(issuer) == "" || strings.TrimSpace(subject) == "" {
		return uuid.Nil, model.NewError(model.CodeValidationFailed, "exchange requires issuer and subject")
	}
	if !exchangeStorageRE.MatchString(storageID) {
		return uuid.Nil, model.NewError(model.CodeValidationFailed, "storage_id must be 32 lowercase hex")
	}
	if !exchangeUUIDRE.MatchString(coderUUID) {
		return uuid.Nil, model.NewError(model.CodeValidationFailed, "coder_uuid must be canonical lowercase UUID")
	}
	id, err := uuid.Parse(coderUUID)
	if err != nil || id.String() != coderUUID {
		return uuid.Nil, model.NewError(model.CodeValidationFailed, "coder_uuid must be canonical lowercase UUID")
	}
	if !exchangeNCUIDRE.MatchString(ncUID) {
		return uuid.Nil, model.NewError(model.CodeValidationFailed, "nc_uid is invalid")
	}
	if posix < 1000 || posix > 2147483646 {
		return uuid.Nil, model.NewError(model.CodeValidationFailed, "posix_uid must be an ordinary non-root UID")
	}
	return id, nil
}

func bumpExchangeLedger(ctx context.Context, tx pgx.Tx, id uuid.UUID) error {
	_, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1 WHERE coder_user_id=$1`, id)
	return err
}

func (s *PG) exchangeLock(ctx context.Context, tx pgx.Tx, storageID string) error {
	_, err := tx.Exec(ctx, `SELECT pg_advisory_xact_lock(hashtext($1))`, "exchange:"+storageID)
	return err
}

const exchangeCols = `storage_id, coder_user_id, issuer, subject, nc_uid, posix_uid,
	identity_active, group_present, manual_revoked, enabled, generation,
	claim, namespace, phase, pvc_uid, volume_handle, revision`

func scanExchangeRecord(row pgx.Row) (*ExchangeRecord, error) {
	var r ExchangeRecord
	var id uuid.UUID
	err := row.Scan(&r.StorageID, &id, &r.Issuer, &r.Subject, &r.NCUID, &r.PosixUID,
		&r.IdentityActive, &r.GroupPresent, &r.ManualRevoked, &r.Enabled, &r.Generation,
		&r.Claim, &r.Namespace, &r.Phase, &r.PVCUID, &r.VolumeHandle, &r.Revision)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	r.CoderUUID = id
	r.ExchangeBinding = ExchangeBinding{StorageID: r.StorageID, CoderUUID: id, NCUID: r.NCUID,
		PosixUID: r.PosixUID, Enabled: r.Enabled, Generation: r.Generation}
	return &r, nil
}

func (s *PG) exchangeByStorage(ctx context.Context, tx pgx.Tx, storageID string) (*ExchangeRecord, error) {
	q := s.pool.QueryRow
	if tx != nil {
		q = tx.QueryRow
	}
	return scanExchangeRecord(q(ctx, `SELECT `+exchangeCols+` FROM exchange_bindings WHERE storage_id=$1`, storageID))
}

func (s *PG) exchangeByCoder(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*ExchangeRecord, error) {
	q := s.pool.QueryRow
	if tx != nil {
		q = tx.QueryRow
	}
	return scanExchangeRecord(q(ctx, `SELECT `+exchangeCols+` FROM exchange_bindings WHERE coder_user_id=$1`, id))
}

func (s *PG) GetExchangeBinding(ctx context.Context, id uuid.UUID) (*ExchangeBinding, error) {
	r, err := s.exchangeByCoder(ctx, nil, id)
	if err != nil || r == nil {
		return nil, err
	}
	b := r.ExchangeBinding
	return &b, nil
}

func (s *PG) GetExchangeRecord(ctx context.Context, id uuid.UUID) (*ExchangeRecord, error) {
	return s.exchangeByCoder(ctx, nil, id)
}

// GetExchangeRecordByStorageID returns the full server-side record. It is
// used by the permission-limited revocation-fact reader and the single-account
// synchronizer.
func (s *PG) GetExchangeRecordByStorageID(ctx context.Context, storageID string) (*ExchangeRecord, error) {
	if !exchangeStorageRE.MatchString(storageID) {
		return nil, model.NewError(model.CodeValidationFailed, "storage_id must be 32 lowercase hex")
	}
	return s.exchangeByStorage(ctx, nil, storageID)
}

// GetExchangeRecordByIssuerSubject performs an exact trusted-issuer+subject
// lookup. It is deliberately not a username/email search.
func (s *PG) GetExchangeRecordByIssuerSubject(ctx context.Context, issuer, subject string) (*ExchangeRecord, error) {
	if strings.TrimSpace(issuer) == "" || strings.TrimSpace(subject) == "" {
		return nil, model.NewError(model.CodeValidationFailed, "issuer and subject are required")
	}
	return scanExchangeRecord(s.pool.QueryRow(ctx, `SELECT `+exchangeCols+` FROM exchange_bindings WHERE issuer=$1 AND subject=$2`, issuer, subject))
}

// ExchangeRevocationFact is the permission-limited, read-only fact consumed by
// downstream workers. It is derived from the same binding row as desired-state.
type ExchangeRevocationFact struct {
	Revoked             bool   `json:"revoked"`
	FullAccountDisabled bool   `json:"full_account_disabled"`
	AccountDisabled     bool   `json:"account_disabled"`
	GroupRemoved        bool   `json:"group_removed"`
	ManualRevoked       bool   `json:"manual_revoked"`
	Scope               string `json:"scope"`
}

// Revocation derives the fact without creating a second source of truth.
func (r *ExchangeRecord) Revocation() ExchangeRevocationFact {
	if r == nil {
		return ExchangeRevocationFact{}
	}
	fact := ExchangeRevocationFact{
		Revoked:             !r.Enabled || r.Phase == "revoked",
		FullAccountDisabled: !r.IdentityActive,
		AccountDisabled:     !r.IdentityActive,
		GroupRemoved:        !r.GroupPresent,
		ManualRevoked:       r.ManualRevoked,
	}
	switch {
	case !r.IdentityActive:
		fact.Scope = "full_account"
	case !r.GroupPresent:
		fact.Scope = "group"
	case r.ManualRevoked:
		fact.Scope = "manual"
	case fact.Revoked:
		fact.Scope = "revoked"
	default:
		fact.Scope = "none"
	}
	return fact
}

func (s *PG) ListExchangeBindings(ctx context.Context) ([]ExchangeBinding, error) {
	rows, err := s.pool.Query(ctx, `SELECT storage_id,coder_user_id,nc_uid,posix_uid,enabled,generation FROM exchange_bindings ORDER BY storage_id`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []ExchangeBinding{}
	for rows.Next() {
		var b ExchangeBinding
		if err := rows.Scan(&b.StorageID, &b.CoderUUID, &b.NCUID, &b.PosixUID, &b.Enabled, &b.Generation); err != nil {
			return nil, err
		}
		out = append(out, b)
	}
	return out, rows.Err()
}

func (s *PG) exchangeHomeMatches(ctx context.Context, tx pgx.Tx, id uuid.UUID, posix int) error {
	var status, namespace string
	var uid, gid *int
	err := tx.QueryRow(ctx, `SELECT status, uid, gid, COALESCE(namespace,'') FROM homes WHERE coder_user_id=$1 FOR UPDATE`, id).
		Scan(&status, &uid, &gid, &namespace)
	if errors.Is(err, pgx.ErrNoRows) {
		return model.NewError(model.CodeConflict, "home registration missing").WithDetail("reason", "home_missing")
	}
	if err != nil {
		return err
	}
	if status != string(model.HomeReady) || uid == nil || gid == nil {
		return model.NewError(model.CodeConflict, "home registration is not ready").WithDetail("reason", "home_not_ready")
	}
	if *uid != posix || *gid != posix {
		return model.NewError(model.CodeConflict, "exchange posix uid does not match home registration").WithDetail("reason", "home_uid_mismatch")
	}
	if namespace != "" && namespace != model.NamespaceFor(id) {
		return model.NewError(model.CodeConflict, "home namespace does not match the subject").WithDetail("reason", "home_namespace_mismatch")
	}
	return nil
}

func (s *PG) ImportExchangeBinding(ctx context.Context, in ExchangeImportInput, actor uuid.UUID, now time.Time) (*ExchangeRecord, error) {
	if in.Active == nil || in.GroupPresent == nil {
		return nil, model.NewError(model.CodeValidationFailed, "active and group_present must be strict booleans")
	}
	id, err := validateExchangeIdentity(in.Issuer, in.Subject, in.StorageID, in.CoderUUID, in.NCUID, in.PosixUID)
	if err != nil {
		return nil, err
	}
	active, group := *in.Active, *in.GroupPresent
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if err := s.exchangeLock(ctx, tx, in.StorageID); err != nil {
		return nil, err
	}
	if err := s.exchangeHomeMatches(ctx, tx, id, in.PosixUID); err != nil {
		return nil, err
	}
	existing, err := s.exchangeByStorage(ctx, tx, in.StorageID)
	if err != nil {
		return nil, err
	}
	expected := exchangeClaim(in.StorageID)
	namespace := model.NamespaceFor(id)
	if existing != nil {
		if existing.Issuer != in.Issuer || existing.Subject != in.Subject || existing.CoderUUID != id ||
			existing.NCUID != in.NCUID || existing.PosixUID != in.PosixUID || existing.Claim != expected || existing.Namespace != namespace {
			return nil, model.NewError(model.CodeConflict, "exchange binding identity does not match the existing record").WithDetail("reason", "binding_identity_conflict")
		}
		if in.ExpectedGeneration != nil && *in.ExpectedGeneration != existing.Generation {
			return nil, model.NewError(model.CodeConflict, "exchange binding generation is stale").WithDetail("reason", "stale_generation")
		}
		enabled := active && group && !existing.ManualRevoked
		phase := existing.Phase
		if !enabled && phase != "revoked" {
			phase = "revoked"
		}
		changed := active != existing.IdentityActive || group != existing.GroupPresent || enabled != existing.Enabled || phase != existing.Phase
		if !changed {
			if err := tx.Commit(ctx); err != nil {
				return nil, err
			}
			return existing, nil
		}
		if _, err := tx.Exec(ctx, `UPDATE exchange_bindings SET identity_active=$2,group_present=$3,enabled=$4,phase=$5,generation=generation+1,revision=revision+1,updated_at=$6 WHERE storage_id=$1`,
			in.StorageID, active, group, enabled, phase, now); err != nil {
			return nil, err
		}
		if err := bumpExchangeLedger(ctx, tx, existing.CoderUUID); err != nil {
			return nil, err
		}
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return s.exchangeByStorage(ctx, nil, in.StorageID)
	}
	if in.ExpectedGeneration != nil && *in.ExpectedGeneration != 1 {
		return nil, model.NewError(model.CodeConflict, "new exchange binding must start at generation 1").WithDetail("reason", "stale_generation")
	}
	for _, check := range []struct{ col, val string }{
		{"coder_user_id", id.String()}, {"nc_uid", in.NCUID}, {"posix_uid", strconv.Itoa(in.PosixUID)},
		{"claim", expected}, {"namespace", namespace},
	} {
		var exists bool
		if err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM exchange_bindings WHERE `+check.col+`::text=$1)`, check.val).Scan(&exists); err != nil {
			return nil, err
		}
		if exists {
			return nil, model.NewError(model.CodeConflict, "exchange identity or resource is already bound").WithDetail("reason", "cross_user_reuse")
		}
	}
	var exists bool
	if err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM exchange_bindings WHERE (issuer=$1 AND subject=$2) OR storage_id=$3)`, in.Issuer, in.Subject, in.StorageID).Scan(&exists); err != nil {
		return nil, err
	}
	if exists {
		return nil, model.NewError(model.CodeConflict, "issuer+subject or storage_id is already bound").WithDetail("reason", "binding_conflict")
	}
	enabled := active && group
	_, err = tx.Exec(ctx, `INSERT INTO exchange_bindings(storage_id,issuer,subject,coder_user_id,nc_uid,posix_uid,claim,namespace,identity_active,group_present,manual_revoked,enabled,generation,phase,capacity_bytes,pvc_uid,volume_handle,revision,created_at,updated_at)
		VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,false,$11,1,'pending',$12,'','',1,$13,$13)`,
		in.StorageID, in.Issuer, in.Subject, id, in.NCUID, in.PosixUID, expected, namespace, active, group, enabled, ExchangeCapacityBytes, now)
	if err != nil {
		return nil, err
	}
	if err := bumpExchangeLedger(ctx, tx, id); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.exchangeByStorage(ctx, nil, in.StorageID)
}

func (s *PG) SyncExchangeStatus(ctx context.Context, storageID string, active, group bool, expected *int64, actor uuid.UUID, now time.Time) (*ExchangeRecord, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if err := s.exchangeLock(ctx, tx, storageID); err != nil {
		return nil, err
	}
	existing, err := s.exchangeByStorage(ctx, tx, storageID)
	if err != nil {
		return nil, err
	}
	if existing == nil {
		return nil, model.NewError(model.CodeNotFound, "exchange binding not found")
	}
	if expected != nil && *expected != existing.Generation {
		return nil, model.NewError(model.CodeConflict, "exchange binding generation is stale").WithDetail("reason", "stale_generation")
	}
	enabled := active && group && !existing.ManualRevoked
	phase := existing.Phase
	if !enabled && phase != "revoked" {
		phase = "revoked"
	}
	if active == existing.IdentityActive && group == existing.GroupPresent && enabled == existing.Enabled && phase == existing.Phase {
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return existing, nil
	}
	if _, err := tx.Exec(ctx, `UPDATE exchange_bindings SET identity_active=$2,group_present=$3,enabled=$4,phase=$5,generation=generation+1,revision=revision+1,updated_at=$6 WHERE storage_id=$1`, storageID, active, group, enabled, phase, now); err != nil {
		return nil, err
	}
	if err := bumpExchangeLedger(ctx, tx, existing.CoderUUID); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.exchangeByStorage(ctx, nil, storageID)
}

func (s *PG) RevokeExchange(ctx context.Context, storageID string, actor uuid.UUID, now time.Time) (*ExchangeRecord, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if err := s.exchangeLock(ctx, tx, storageID); err != nil {
		return nil, err
	}
	existing, err := s.exchangeByStorage(ctx, tx, storageID)
	if err != nil {
		return nil, err
	}
	if existing == nil {
		return nil, model.NewError(model.CodeNotFound, "exchange binding not found")
	}
	if existing.ManualRevoked && existing.Phase == "revoked" {
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return existing, nil
	}
	if _, err := tx.Exec(ctx, `UPDATE exchange_bindings SET manual_revoked=true,enabled=false,phase='revoked',generation=generation+1,revision=revision+1,updated_at=$2 WHERE storage_id=$1`, storageID, now); err != nil {
		return nil, err
	}
	if err := bumpExchangeLedger(ctx, tx, existing.CoderUUID); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.exchangeByStorage(ctx, nil, storageID)
}

func (s *PG) RestoreExchange(ctx context.Context, storageID string, actor uuid.UUID, now time.Time) (*ExchangeRecord, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if err := s.exchangeLock(ctx, tx, storageID); err != nil {
		return nil, err
	}
	existing, err := s.exchangeByStorage(ctx, tx, storageID)
	if err != nil {
		return nil, err
	}
	if existing == nil {
		return nil, model.NewError(model.CodeNotFound, "exchange binding not found")
	}
	if !existing.ManualRevoked && existing.Phase != "revoked" {
		return nil, model.NewError(model.CodeConflict, "exchange binding is not revoked").WithDetail("reason", "not_revoked")
	}
	enabled := existing.IdentityActive && existing.GroupPresent
	phase := "revoked"
	if enabled {
		phase = "pending"
	}
	if _, err := tx.Exec(ctx, `UPDATE exchange_bindings SET manual_revoked=false,enabled=$2,phase=$3,pvc_uid='',volume_handle='',generation=generation+1,revision=revision+1,updated_at=$4 WHERE storage_id=$1`, storageID, enabled, phase, now); err != nil {
		return nil, err
	}
	if err := bumpExchangeLedger(ctx, tx, existing.CoderUUID); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.exchangeByStorage(ctx, nil, storageID)
}

func (s *PG) RecordExchangeObservation(ctx context.Context, o ExchangeObservation, now time.Time) (*ExchangeRecord, error) {
	if o.CapacityBytes != ExchangeCapacityBytes || o.PosixUID < 1000 || o.PosixUID > 2147483646 || o.Generation < 1 {
		return nil, model.NewError(model.CodeValidationFailed, "exchange observation has invalid capacity or identity")
	}
	if strings.TrimSpace(o.PVCUID) == "" || strings.TrimSpace(o.VolumeHandle) == "" {
		return nil, model.NewError(model.CodeValidationFailed, "exchange ready observation requires pvc_uid and volume_handle")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if err := s.exchangeLock(ctx, tx, o.StorageID); err != nil {
		return nil, err
	}
	existing, err := s.exchangeByStorage(ctx, tx, o.StorageID)
	if err != nil {
		return nil, err
	}
	if existing == nil {
		return nil, model.NewError(model.CodeNotFound, "exchange binding not found")
	}
	if existing.CoderUUID.String() != o.CoderUUID || existing.Namespace != o.Namespace || existing.Claim != o.Claim ||
		existing.PosixUID != o.PosixUID || existing.Generation != o.Generation || existing.Phase == "revoked" || existing.ManualRevoked || !existing.Enabled {
		return nil, model.NewError(model.CodeConflict, "exchange observation does not match the current binding").WithDetail("reason", "stale_or_mismatched_observation")
	}
	if existing.Phase == "ready" {
		if existing.PVCUID == o.PVCUID && existing.VolumeHandle == o.VolumeHandle {
			if err := tx.Commit(ctx); err != nil {
				return nil, err
			}
			return existing, nil
		}
		return nil, model.NewError(model.CodeConflict, "exchange volume cannot be replaced").WithDetail("reason", "volume_change")
	}
	if existing.Phase != "pending" {
		return nil, model.NewError(model.CodeConflict, "exchange binding is not pending")
	}
	if _, err := tx.Exec(ctx, `UPDATE exchange_bindings SET phase='ready',pvc_uid=$2,volume_handle=$3,revision=revision+1,updated_at=$4 WHERE storage_id=$1 AND phase='pending' AND enabled=true AND generation=$5`, o.StorageID, o.PVCUID, o.VolumeHandle, now, o.Generation); err != nil {
		return nil, err
	}
	if err := bumpExchangeLedger(ctx, tx, existing.CoderUUID); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.exchangeByStorage(ctx, nil, o.StorageID)
}
