package httpapi

import (
	"encoding/json"
	"net/http"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type homeObservationRequest struct {
	OwnerID     uuid.UUID `json:"owner_id"`
	VolumeName  string    `json:"volume_name"`
	BackendKind string    `json:"backend_kind"`
	ObservedAt  time.Time `json:"observed_at,omitempty"`
	Usage       *struct {
		UsedBytes  *int64    `json:"used_bytes"`
		Source     string    `json:"source"`
		ObservedAt time.Time `json:"observed_at,omitempty"`
		ProjectID  *int      `json:"project_id,omitempty"`
	} `json:"usage,omitempty"`
	Location *struct {
		Kind       string              `json:"kind"`
		Nodes      []store.StorageNode `json:"nodes"`
		ObservedAt time.Time           `json:"observed_at,omitempty"`
	} `json:"location,omitempty"`
}

func (s *Server) handleHomeObservation(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body homeObservationRequest
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if body.OwnerID == uuid.Nil || body.VolumeName == "" || (body.BackendKind != "nfs" && body.BackendKind != "longhorn") {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "owner_id, volume_name and backend_kind are required"))
		return
	}
	home, err := s.Store.GetHome(r.Context(), body.OwnerID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if home.VolumeName == "" || home.VolumeName != body.VolumeName {
		writeErr(w, r, model.NewError(model.CodeConflict, "observation does not match the current Home volume"))
		return
	}
	if home.BackendKind == "" {
		if body.BackendKind != "nfs" {
			writeErr(w, r, model.NewError(model.CodeConflict, "unregistered Home backend"))
			return
		}
	} else if body.BackendKind != home.BackendKind {
		writeErr(w, r, model.NewError(model.CodeConflict, "observation backend does not match the registered Home backend"))
		return
	}
	now := s.now().UTC()
	outer := body.ObservedAt
	if !outer.IsZero() && outer.After(now.Add(5*time.Minute)) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "observation time is in the future"))
		return
	}
	observed := func(inner time.Time) time.Time {
		if !inner.IsZero() {
			return inner
		}
		return outer
	}
	var loc *store.HomeStorageLocation
	if body.Location != nil {
		at := observed(body.Location.ObservedAt)
		if at.IsZero() || at.After(now.Add(5*time.Minute)) {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "location observed_at is required and not in the future"))
			return
		}
		if body.Location.Kind != body.BackendKind || len(body.Location.Nodes) == 0 {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "location kind/nodes do not match"))
			return
		}
		for _, n := range body.Location.Nodes {
			if n.Name == "" {
				writeErr(w, r, model.NewError(model.CodeValidationFailed, "location node name is required"))
				return
			}
		}
		loc = &store.HomeStorageLocation{OwnerID: body.OwnerID, VolumeName: body.VolumeName,
			Kind: body.Location.Kind, Nodes: body.Location.Nodes, ObservedAt: at}
	}
	var usage *store.HomeUsageObservation
	if body.Usage != nil {
		if body.Usage.UsedBytes == nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "usage.used_bytes is required and must not be null"))
			return
		}
		if *body.Usage.UsedBytes < 0 || *body.Usage.UsedBytes > 9007199254740991 || body.Usage.Source == "" {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "usage used_bytes/source are invalid"))
			return
		}
		if body.Usage.Source != "project_quota" && body.Usage.Source != "filesystem_quota" {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "usage source is not supported"))
			return
		}
		if body.BackendKind == "nfs" && (body.Usage.ProjectID == nil || home.ProjectID == nil || *body.Usage.ProjectID != *home.ProjectID) {
			writeErr(w, r, model.NewError(model.CodeConflict, "usage project does not match the registered Home project"))
			return
		}
		at := observed(body.Usage.ObservedAt)
		if at.IsZero() || at.After(now.Add(5*time.Minute)) {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "usage observed_at is required and not in the future"))
			return
		}
		usage = &store.HomeUsageObservation{OwnerID: body.OwnerID, VolumeName: body.VolumeName,
			BackendKind: body.BackendKind, UsedBytes: *body.Usage.UsedBytes, Source: body.Usage.Source, ObservedAt: at}
	}
	if loc == nil && usage == nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "at least one of usage/location is required"))
		return
	}
	if err := s.Store.SaveHomeObservations(r.Context(), loc, usage, now); err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"accepted": true, "owner_id": body.OwnerID,
		"volume_name": body.VolumeName, "backend_kind": body.BackendKind})
}
