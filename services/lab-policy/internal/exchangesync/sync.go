// Package exchangesync is the default-disabled, single-binding Keycloak
// identity synchronizer for the R50 exchange pilot.
package exchangesync

import (
	"context"
	"errors"
	"regexp"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

var storagePattern = regexp.MustCompile(`^[0-9a-f]{32}$`)

// Config identifies exactly one trusted binding. Username and email are
// deliberately not accepted: the Keycloak subject must match the stored
// issuer+subject binding, never a caller-supplied display identity.
type Config struct {
	Enabled   bool
	Issuer    string
	Subject   string
	StorageID string
	Group     string
	AdminURL  string
	Token     string
	Timeout   time.Duration
	Now       func() time.Time
	HTTP      HTTPDoer
}

// State is the machine-readable result of one synchronization. It separates
// "executed", "readback confirmed" and "retryable", and never implies restore.
type State struct {
	SyncEnabled       bool                         `json:"sync_enabled"`
	Status            string                       `json:"status"`
	Executed          bool                         `json:"executed"`
	ReadbackConfirmed bool                         `json:"readback_confirmed"`
	Retryable         bool                         `json:"retryable"`
	Reason            string                       `json:"reason,omitempty"`
	StorageID         string                       `json:"storage_id,omitempty"`
	Issuer            string                       `json:"issuer,omitempty"`
	Subject           string                       `json:"subject,omitempty"`
	CoderUUID         string                       `json:"coder_uuid,omitempty"`
	NCUID             string                       `json:"nc_uid,omitempty"`
	PosixUID          int                          `json:"posix_uid,omitempty"`
	BindingEnabled    bool                         `json:"binding_enabled"`
	IdentityActive    bool                         `json:"identity_active"`
	GroupPresent      bool                         `json:"group_present"`
	ManualRevoked     bool                         `json:"manual_revoked"`
	Phase             string                       `json:"phase,omitempty"`
	GenerationBefore  int64                        `json:"generation_before"`
	GenerationAfter   int64                        `json:"generation_after"`
	Revocation        store.ExchangeRevocationFact `json:"revocation"`
}

// Syncer is a single-account caller. It intentionally has no batch/username
// lookup mode: one Config can only address one issuer+subject+storage binding.
type Syncer struct {
	cfg Config
	now func() time.Time
}

func New(cfg Config) *Syncer {
	now := cfg.Now
	if now == nil {
		now = time.Now
	}
	return &Syncer{cfg: cfg, now: now}
}

func (s *Syncer) blocked(reason string, retry bool, rec *store.ExchangeRecord) (State, error) {
	st := State{SyncEnabled: true, Status: "blocked", Retryable: retry, Reason: reason}
	if rec != nil {
		st.StorageID, st.Issuer, st.Subject = rec.StorageID, rec.Issuer, rec.Subject
		st.CoderUUID, st.NCUID, st.PosixUID = rec.CoderUUID.String(), rec.NCUID, rec.PosixUID
		st.BindingEnabled, st.IdentityActive, st.GroupPresent = rec.Enabled, rec.IdentityActive, rec.GroupPresent
		st.ManualRevoked, st.Phase = rec.ManualRevoked, rec.Phase
		st.GenerationBefore, st.GenerationAfter = rec.Generation, rec.Generation
		st.Revocation = rec.Revocation()
	}
	return st, errors.New(reason)
}

// Validate checks the trusted single-binding configuration.
func (cfg Config) Validate() error { return validateConfig(cfg) }

func validateConfig(cfg Config) error {
	if !storagePattern.MatchString(cfg.StorageID) {
		return errors.New("storage_id must be 32 lowercase hex")
	}
	if strings.TrimSpace(cfg.Issuer) == "" || strings.TrimSpace(cfg.Subject) == "" {
		return errors.New("trusted issuer and subject are required")
	}
	if strings.TrimSpace(cfg.Group) == "" {
		return errors.New("authorized group is required")
	}
	if strings.TrimSpace(cfg.AdminURL) == "" {
		return errors.New("Keycloak admin URL is required")
	}
	return nil
}

// Backend is the Policy read/write surface. The command uses the existing
// internal HTTP endpoints; tests may use StoreBackend against a temporary PG.
type Backend interface {
	GetBinding(ctx context.Context, storageID string) (*store.ExchangeRecord, error)
	SyncStatus(ctx context.Context, storageID string, active, group bool, expected int64) error
}

// StoreBackend adapts the store for isolated temp-PG tests and plans.
type StoreBackend struct {
	PG  *store.PG
	Now func() time.Time
}

func (b *StoreBackend) GetBinding(ctx context.Context, storageID string) (*store.ExchangeRecord, error) {
	if b == nil || b.PG == nil {
		return nil, errors.New("store backend unavailable")
	}
	return b.PG.GetExchangeRecordByStorageID(ctx, storageID)
}
func (b *StoreBackend) SyncStatus(ctx context.Context, storageID string, active, group bool, expected int64) error {
	if b == nil || b.PG == nil {
		return errors.New("store backend unavailable")
	}
	now := time.Now().UTC()
	if b.Now != nil {
		now = b.Now().UTC()
	}
	_, err := b.PG.SyncExchangeStatus(ctx, storageID, active, group, &expected, uuid.Nil, now)
	return err
}

// Sync is the temp-PG convenience wrapper used by package tests.
func (s *Syncer) Sync(ctx context.Context, pg *store.PG) (State, error) {
	if !s.cfg.Enabled {
		return State{SyncEnabled: false, Status: "disabled"}, nil
	}
	if pg == nil {
		return s.blocked("store_unavailable", false, nil)
	}
	return s.SyncBackend(ctx, &StoreBackend{PG: pg, Now: s.now})
}

// SyncBackend runs one exact binding lookup, one Keycloak read, one optimistic
// update through the configured Policy backend and one readback verification.
// Disabled means no DB, network or write action.
func (s *Syncer) SyncBackend(ctx context.Context, backend Backend) (State, error) {
	if !s.cfg.Enabled {
		return State{SyncEnabled: false, Status: "disabled"}, nil
	}
	if backend == nil {
		return s.blocked("policy_unavailable", false, nil)
	}
	if err := validateConfig(s.cfg); err != nil {
		return s.blocked("config_invalid", false, nil)
	}
	rec, err := backend.GetBinding(ctx, s.cfg.StorageID)
	if err != nil {
		return s.blocked("binding_lookup_failed", true, nil)
	}
	if rec == nil {
		return s.blocked("binding_not_found", false, nil)
	}
	if rec.StorageID != s.cfg.StorageID || rec.Issuer != s.cfg.Issuer || rec.Subject != s.cfg.Subject ||
		rec.Claim != "exchange-"+s.cfg.StorageID || rec.Namespace != model.NamespaceFor(rec.CoderUUID) || rec.CoderUUID == uuid.Nil {
		return s.blocked("binding_mismatch", false, rec)
	}
	kc := NewKeycloak(s.cfg.AdminURL, s.cfg.Token, s.cfg.HTTP, s.cfg.Timeout)
	user, err := kc.User(ctx, s.cfg.Subject)
	if err != nil {
		return s.blocked("keycloak_unavailable", retryableKC(err), rec)
	}
	if user.ID != s.cfg.Subject {
		return s.blocked("subject_mismatch", false, rec)
	}
	active := *user.Enabled
	group, err := kc.IsGroupMember(ctx, s.cfg.Subject, s.cfg.Group)
	if err != nil {
		return s.blocked("keycloak_group_lookup_failed", retryableKC(err), rec)
	}
	before := rec.Generation
	expected := before
	if err := backend.SyncStatus(ctx, s.cfg.StorageID, active, group, expected); err != nil {
		reason := "sync_failed"
		retry := true
		if strings.Contains(err.Error(), "stale") {
			reason = "stale_generation"
		}
		return s.blocked(reason, retry, rec)
	}
	read, err := backend.GetBinding(ctx, s.cfg.StorageID)
	if err != nil || read == nil {
		return s.blocked("readback_failed", true, rec)
	}
	st := State{SyncEnabled: true, Status: "synced", Executed: true, ReadbackConfirmed: true,
		StorageID: read.StorageID, Issuer: read.Issuer, Subject: read.Subject, CoderUUID: read.CoderUUID.String(),
		NCUID: read.NCUID, PosixUID: read.PosixUID, BindingEnabled: read.Enabled, IdentityActive: read.IdentityActive,
		GroupPresent: read.GroupPresent, ManualRevoked: read.ManualRevoked, Phase: read.Phase,
		GenerationBefore: before, GenerationAfter: read.Generation, Revocation: read.Revocation()}
	if read.StorageID != s.cfg.StorageID || read.Issuer != s.cfg.Issuer || read.Subject != s.cfg.Subject ||
		read.CoderUUID != rec.CoderUUID || read.IdentityActive != active || read.GroupPresent != group ||
		read.ManualRevoked != rec.ManualRevoked || read.Claim != rec.Claim || read.Namespace != rec.Namespace ||
		read.PVCUID != rec.PVCUID || read.VolumeHandle != rec.VolumeHandle {
		st.Status, st.ReadbackConfirmed, st.Reason, st.Retryable = "blocked", false, "readback_mismatch", true
		return st, errors.New("exchange readback mismatch")
	}
	expectedAfter := before
	if active != rec.IdentityActive || group != rec.GroupPresent {
		expectedAfter++
	}
	if read.Generation != expectedAfter || read.Enabled != (active && group && !read.ManualRevoked) {
		st.Status, st.ReadbackConfirmed, st.Reason, st.Retryable = "blocked", false, "readback_generation_mismatch", true
		return st, errors.New("exchange readback generation mismatch")
	}
	if read.Generation == before {
		st.Status = "unchanged"
	} else {
		st.Status = "synced"
	}
	switch {
	case !read.IdentityActive:
		st.Reason = "account_disabled"
	case !read.GroupPresent:
		st.Reason = "group_removed"
	case read.ManualRevoked:
		st.Reason = "manual_revoked"
	case read.Phase == "revoked":
		st.Reason = "reactivation_requires_restore"
	}
	return st, nil
}

func retryableKC(err error) bool {
	var ke *KeycloakError
	if errors.As(err, &ke) {
		return ke.Retryable
	}
	return true
}

// BlockedState is used by callers that need a state envelope around validation
// failures before a Syncer exists.
func BlockedState(reason string, retry bool) State {
	return State{SyncEnabled: true, Status: "blocked", Retryable: retry, Reason: reason}
}
