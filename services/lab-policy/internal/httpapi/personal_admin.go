package httpapi

import (
	"context"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) handleAdminListPersonalImages(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	if !s.PersonalImagesEnabled {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled"))
		return
	}
	items, err := s.Store.ListPersonalImages(r.Context(), nil, true)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	out := make([]personalImageView, 0, len(items))
	for i := range items {
		p := &items[i]
		if !s.personalInScope(p) {
			continue
		}
		out = append(out, s.personalItemView(p, true))
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": out})
}

func (s *Server) handleAdminPersonalAction(action string) func(http.ResponseWriter, *http.Request, *auth.Identity) {
	return func(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
		if !s.requireAdmin(w, r, id) {
			return
		}
		if !s.PersonalImagesEnabled || ((action == "approve" || action == "publish") && strings.TrimSpace(s.ImageStorage.URL) == "") {
			s.personalImagesEnabled(w, r)
			return
		}
		imageID, err := uuid.Parse(r.PathValue("id"))
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
			return
		}
		p, err := s.Store.GetPersonalImage(r.Context(), imageID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		if p == nil {
			writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
			return
		}
		if !s.personalInScope(p) || (s.PersonalImagePilotOwner != uuid.Nil && action == "publish") {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "outside private pilot scope"))
			return
		}
		var body personalImageAction
		if !readRequestObject(w, r, &body) {
			return
		}
		body.Digest = strings.TrimSpace(body.Digest)
		body.Reason = strings.TrimSpace(body.Reason)
		if body.Action != "" && body.Action != action {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "mismatched image action"))
			return
		}
		switch action {
		case "approve":
			p, err = s.Store.ApprovePersonalImage(r.Context(), p.ID, id.SubjectID, body.Digest, body.Reason, s.now())
		case "publish":
			if body.Reason == "" {
				body.Reason = "publish"
			}
			p, err = s.Store.PublishPersonalImage(r.Context(), p, body.Digest, body.Reason, s.now())
		case "reject", "revoke":
			p, err = s.closePersonalImage(r.Context(), p, store.ImageDecision(action), body.Reason)
		default:
			err = model.NewError(model.CodeValidationFailed, "unknown image action")
		}
		if err != nil {
			writeErr(w, r, err)
			return
		}
		writeJSON(w, http.StatusOK, s.personalItemView(p, true))
	}
}

func (s *Server) handlePersonalRevoke(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	p := s.ownedImage(w, r, id)
	if p == nil {
		return
	}
	// Keep clients predating conditional cancellation working. The row
	// version checked under lock by ClosePersonalImage covers changes
	// between this check and the decision, including a concurrent complete.
	query, err := url.ParseQuery(r.URL.RawQuery)
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid cancellation query"))
		return
	}
	if values, ok := query["expected_status"]; ok && (len(values) != 1 || values[0] != p.Status) {
		writeErr(w, r, model.NewError(model.CodeConflict, "镜像状态已变化，请刷新后确认。"))
		return
	}
	p, err = s.closePersonalImage(r.Context(), p, store.WithdrawImage, "revoked_by_owner")
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, s.personalItemView(p, false))
}

func (s *Server) closePersonalImage(ctx context.Context, p *model.PersonalImage, action store.ImageDecision, reason string) (*model.PersonalImage, error) {
	closed, err := s.Store.ClosePersonalImage(ctx, p, action, reason, s.now())
	if err != nil {
		return nil, err
	}
	// Policy closes access first. A repeated close can retry the idempotent
	// storage cleanup without changing an already recorded decision.
	if s.ImageStorage.URL != "" {
		cleanup, cancel := context.WithTimeout(context.WithoutCancel(ctx), 3*time.Second)
		defer cancel()
		if err := s.ImageStorage.Revoke(cleanup, p.ID); err != nil && s.Logger != nil {
			s.Logger.WarnContext(cleanup, "image access closed; storage cleanup must be retried", "image_id", p.ID, "error", err)
		}
	}
	return closed, nil
}

func (s *Server) handlePersonalJob(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	imageID, err := uuid.Parse(r.PathValue("id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "job not found"))
		return
	}
	action := r.URL.Query().Get("action")
	digest := r.URL.Query().Get("digest")
	leaseID := r.URL.Query().Get("lease_id")
	job, err := s.Store.GetPersonalImageJob(r.Context(), imageID, action, digest, leaseID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, job)
}
