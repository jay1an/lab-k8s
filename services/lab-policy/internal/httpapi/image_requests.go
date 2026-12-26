package httpapi

import (
	"encoding/json"
	"net/http"
	"net/url"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) handleListMyImageRequests(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	items, err := s.Store.ListImageRequests(r.Context(), &id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.ImageRequest{}
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items})
}

type imageRequestCreate struct {
	Purpose              string               `json:"purpose"`
	BaseEnvironment      string               `json:"base_environment"`
	Packages             []model.ImagePackage `json:"packages"`
	GPURequired          bool                 `json:"gpu_required"`
	NVCCRequired         bool                 `json:"nvcc_required"`
	ReferenceURLs        []string             `json:"reference_urls"`
	RelatedEnvironmentID string               `json:"related_environment_id"`
}

func (s *Server) handleCreateImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	var body imageRequestCreate
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if !validText(body.Purpose, purposeLimit, true) || strings.TrimSpace(body.BaseEnvironment) == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "purpose and base_environment are required"))
		return
	}
	if len(body.Packages) > 100 || len(body.ReferenceURLs) > 10 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "too many packages or reference URLs"))
		return
	}
	for i := range body.Packages {
		if strings.TrimSpace(body.Packages[i].Name) == "" || len(body.Packages[i].Name) > 200 {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "package name is invalid"))
			return
		}
	}
	for _, raw := range body.ReferenceURLs {
		u, err := url.Parse(raw)
		if err != nil || (u.Scheme != "https" && u.Scheme != "http") || u.Host == "" {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "reference_urls must be valid http(s) URLs"))
			return
		}
	}
	req, err := s.Store.CreateImageRequest(r.Context(), model.ImageRequest{
		RequestID: uuid.New(), RequesterID: id.SubjectID, Purpose: body.Purpose, BaseEnvironment: body.BaseEnvironment,
		Packages: body.Packages, GPURequired: body.GPURequired, NVCCRequired: body.NVCCRequired,
		ReferenceURLs: body.ReferenceURLs, RelatedEnvironmentID: body.RelatedEnvironmentID,
	}, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, req)
}

func (s *Server) handleGetImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	rid, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	req, err := s.Store.GetImageRequest(r.Context(), rid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if req.RequesterID != id.SubjectID && !id.IsAdmin {
		writeErr(w, r, store.ErrNotFound)
		return
	}
	writeJSON(w, http.StatusOK, req)
}

func (s *Server) handleCancelImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	rid, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	req, err := s.Store.CancelImageRequest(r.Context(), rid, id.SubjectID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, req)
}

func (s *Server) handleAdminListImageRequests(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	items, err := s.Store.ListImageRequests(r.Context(), nil)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.ImageRequest{}
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items})
}

func (s *Server) handleAdminReviewImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	rid, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	var body struct {
		Decision string `json:"decision"`
		Reason   string `json:"reason"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if (body.Decision != "approve" && body.Decision != "reject") || !validText(body.Reason, purposeLimit, true) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "decision and reason are required"))
		return
	}
	req, err := s.Store.ReviewImageRequest(r.Context(), rid, body.Decision, body.Reason, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, req)
}

func (s *Server) handleAdminProgressImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	rid, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	var body struct {
		State     string     `json:"state"`
		Reason    string     `json:"reason"`
		Delivered *uuid.UUID `json:"delivered_environment_version_id"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if !validText(body.Reason, purposeLimit, false) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason must contain at most 2000 characters"))
		return
	}
	switch body.State {
	case "building", "testing", "available", "failed":
	default:
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid progress state"))
		return
	}
	req, err := s.Store.ProgressImageRequest(r.Context(), rid, body.State, body.Reason, body.Delivered, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, req)
}
