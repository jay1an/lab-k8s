package httpapi

import (
	"context"
	"encoding/json"

	"github.com/google/uuid"
	"net/http"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type exchangeBindingBody struct {
	StorageID  string `json:"storage_id"`
	CoderUUID  string `json:"coder_uuid"`
	NCUID      string `json:"nc_uid"`
	PosixUID   int    `json:"posix_uid"`
	Enabled    *bool  `json:"enabled"`
	Generation *int64 `json:"generation"`
}

type exchangeImportBody struct {
	Issuer             string               `json:"issuer"`
	Subject            string               `json:"subject"`
	StorageID          string               `json:"storage_id"`
	CoderUUID          string               `json:"coder_uuid"`
	NCUID              string               `json:"nc_uid"`
	PosixUID           int                  `json:"posix_uid"`
	Active             *bool                `json:"active"`
	GroupPresent       *bool                `json:"group_present"`
	ExpectedGeneration *int64               `json:"expected_generation"`
	Generation         *int64               `json:"generation"`
	Binding            *exchangeBindingBody `json:"binding"`
}

type exchangeObservationBody struct {
	StorageID     string `json:"storage_id"`
	CoderUUID     string `json:"coder_uuid"`
	Namespace     string `json:"namespace"`
	Claim         string `json:"claim"`
	PosixUID      int    `json:"posix_uid"`
	CapacityBytes int64  `json:"capacity_bytes"`
	Generation    int64  `json:"generation"`
	PVCUID        string `json:"pvc_uid"`
	VolumeHandle  string `json:"volume_handle"`
}

type exchangeStatusBody struct {
	StorageID          string `json:"storage_id"`
	Active             *bool  `json:"active"`
	GroupPresent       *bool  `json:"group_present"`
	ExpectedGeneration *int64 `json:"expected_generation"`
}

func (s *Server) exchangePilotEnabled(w http.ResponseWriter, r *http.Request) bool {
	if !s.ExchangeEnabled {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "exchange pilot is disabled").WithDetail("reason", "exchange_disabled"))
		return false
	}
	return true
}

func (s *Server) handleAdminListExchange(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	items, err := s.Store.ListExchangeBindings(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, page(items, ""))
}

func (s *Server) handleAdminImportExchange(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) || !s.exchangePilotEnabled(w, r) {
		return
	}
	var body exchangeImportBody
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	if err := dec.Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid exchange import JSON"))
		return
	}
	if body.Binding != nil {
		if body.StorageID == "" {
			body.StorageID = body.Binding.StorageID
		}
		if body.CoderUUID == "" {
			body.CoderUUID = body.Binding.CoderUUID
		}
		if body.NCUID == "" {
			body.NCUID = body.Binding.NCUID
		}
		if body.PosixUID == 0 {
			body.PosixUID = body.Binding.PosixUID
		}
		if body.ExpectedGeneration == nil {
			body.ExpectedGeneration = body.Binding.Generation
		}
	}
	if body.Active == nil || body.GroupPresent == nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "active and group_present must be strict booleans"))
		return
	}
	expected := body.ExpectedGeneration
	if expected == nil {
		expected = body.Generation
	}
	rec, err := s.Store.ImportExchangeBinding(r.Context(), store.ExchangeImportInput{
		Issuer: body.Issuer, Subject: body.Subject, StorageID: body.StorageID,
		CoderUUID: body.CoderUUID, NCUID: body.NCUID, PosixUID: body.PosixUID,
		Active: body.Active, GroupPresent: body.GroupPresent, ExpectedGeneration: expected,
	}, id.SubjectID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, rec.ExchangeBinding)
}

func (s *Server) handleAdminRevokeExchange(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	// Revocation remains available when the pilot is switched off; otherwise
	// an operator could disable the service while already-authorized mounts
	// remain active with no safe withdrawal path.
	if !s.requireAdmin(w, r, id) {
		return
	}
	storageID := r.PathValue("storage_id")
	if !regexpStorageID(storageID) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid storage_id"))
		return
	}
	rec, err := s.Store.RevokeExchange(r.Context(), storageID, id.SubjectID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, rec.ExchangeBinding)
}

func regexpStorageID(v string) bool {
	if len(v) != 32 {
		return false
	}
	for _, c := range v {
		if !(c >= '0' && c <= '9' || c >= 'a' && c <= 'f') {
			return false
		}
	}
	return true
}

func (s *Server) handleExchangeObservation(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.exchangePilotEnabled(w, r) {
		return
	}
	var body exchangeObservationBody
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid exchange observation JSON"))
		return
	}
	rec, err := s.Store.RecordExchangeObservation(r.Context(), store.ExchangeObservation{
		StorageID: body.StorageID, CoderUUID: body.CoderUUID, Namespace: body.Namespace, Claim: body.Claim,
		PosixUID: body.PosixUID, CapacityBytes: body.CapacityBytes, Generation: body.Generation,
		PVCUID: body.PVCUID, VolumeHandle: body.VolumeHandle,
	}, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, rec.ExchangeBinding)
}

func (s *Server) handleExchangeStatus(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.exchangePilotEnabled(w, r) {
		return
	}
	var body exchangeStatusBody
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	if err := dec.Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid exchange status JSON"))
		return
	}
	if body.Active == nil || body.GroupPresent == nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "active and group_present must be strict booleans"))
		return
	}
	if !regexpStorageID(body.StorageID) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid storage_id"))
		return
	}
	rec, err := s.Store.SyncExchangeStatus(r.Context(), body.StorageID, *body.Active, *body.GroupPresent, body.ExpectedGeneration, id.SubjectID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, rec.ExchangeBinding)
}

func (s *Server) handleExchangeRestore(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.exchangePilotEnabled(w, r) {
		return
	}
	storageID := r.PathValue("storage_id")
	if !regexpStorageID(storageID) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid storage_id"))
		return
	}
	rec, err := s.Store.RestoreExchange(r.Context(), storageID, id.SubjectID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, rec.ExchangeBinding)
}

func (s *Server) effectiveExchange(p *store.ExchangeProjection) *store.ExchangeProjection {
	if p == nil {
		return nil
	}
	if s.ExchangeEnabled || p.Phase == "revoked" {
		return p
	}
	c := *p
	c.Phase = "revoked"
	return &c
}

func (s *Server) exchangeProjectionForUser(ctx context.Context, id uuid.UUID) (*store.ExchangeProjection, error) {
	rec, err := s.Store.GetExchangeRecord(ctx, id)
	if err != nil || rec == nil {
		return nil, err
	}
	p := &store.ExchangeProjection{StorageID: rec.StorageID, Claim: rec.Claim, PosixUID: rec.PosixUID, CapacityBytes: store.ExchangeCapacityBytes, Generation: rec.Generation, Phase: rec.Phase, PVCUID: rec.PVCUID, VolumeHandle: rec.VolumeHandle}
	return s.effectiveExchange(p), nil
}

// exchangeProjectionJSON is used by tests and the W3/W4 contract sample. It
// deliberately contains no credential, capacity path or filesystem path.
func exchangeProjectionJSON(p *store.ExchangeProjection) map[string]any {
	if p == nil {
		return nil
	}
	return map[string]any{"storage_id": p.StorageID, "claim": p.Claim, "posix_uid": p.PosixUID,
		"capacity_bytes": p.CapacityBytes, "generation": p.Generation, "phase": p.Phase,
		"pvc_uid": p.PVCUID, "volume_handle": p.VolumeHandle}
}

type exchangeStateResponse struct {
	StorageID      string                       `json:"storage_id"`
	CoderUUID      string                       `json:"coder_uuid"`
	Issuer         string                       `json:"issuer"`
	Subject        string                       `json:"subject"`
	NCUID          string                       `json:"nc_uid"`
	PosixUID       int                          `json:"posix_uid"`
	Enabled        bool                         `json:"enabled"`
	Generation     int64                        `json:"generation"`
	Phase          string                       `json:"phase"`
	Claim          string                       `json:"claim"`
	Namespace      string                       `json:"namespace"`
	PVCUID         string                       `json:"pvc_uid"`
	VolumeHandle   string                       `json:"volume_handle"`
	IdentityActive bool                         `json:"identity_active"`
	GroupPresent   bool                         `json:"group_present"`
	ManualRevoked  bool                         `json:"manual_revoked"`
	Revocation     store.ExchangeRevocationFact `json:"revocation"`
}

// handleExchangeState serves the permission-limited revocation fact and
// readback state. Desired-state remains the source of delivery truth; this is
// the same binding row with explicit account/group/manual facts.
func (s *Server) handleExchangeState(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	storageID := r.PathValue("storage_id")
	if !regexpStorageID(storageID) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid storage_id"))
		return
	}
	rec, err := s.Store.GetExchangeRecordByStorageID(r.Context(), storageID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if rec == nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "exchange binding not found"))
		return
	}
	writeJSON(w, http.StatusOK, exchangeStateResponse{
		StorageID: rec.StorageID, CoderUUID: rec.CoderUUID.String(), Issuer: rec.Issuer, Subject: rec.Subject,
		NCUID: rec.NCUID, PosixUID: rec.PosixUID, Enabled: rec.Enabled, Generation: rec.Generation, Phase: rec.Phase,
		Claim: rec.Claim, Namespace: rec.Namespace, PVCUID: rec.PVCUID, VolumeHandle: rec.VolumeHandle,
		IdentityActive: rec.IdentityActive, GroupPresent: rec.GroupPresent, ManualRevoked: rec.ManualRevoked,
		Revocation: rec.Revocation(),
	})
}
