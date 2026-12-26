package httpapi

import (
	"context"
	"errors"
	"net/http"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type personalImageCreate struct {
	Name        string `json:"name"`
	Pool        string `json:"pool"`
	Source      string `json:"source"`
	SizeBytes   int64  `json:"size_bytes"`
	Reference   string `json:"reference"`
	AllowPublic bool   `json:"allow_public"`
}

type personalImageAction struct {
	Digest string `json:"digest"`
	Reason string `json:"reason"`
	Action string `json:"action"`
}

type personalImageView struct {
	ID          string                     `json:"id"`
	Name        string                     `json:"name"`
	Pool        string                     `json:"pool"`
	Source      string                     `json:"source"`
	Status      string                     `json:"status"`
	Visibility  string                     `json:"visibility"`
	Offset      int64                      `json:"offset"`
	SizeBytes   int64                      `json:"size_bytes"`
	CreatedAt   string                     `json:"created_at"`
	Digest      string                     `json:"digest,omitempty"`
	Reason      string                     `json:"reason,omitempty"`
	Jupyter     *bool                      `json:"jupyter,omitempty"`
	Environment string                     `json:"environment,omitempty"`
	AllowPublic bool                       `json:"allow_public"`
	ChunkHashes []string                   `json:"chunk_hashes,omitempty"`
	OwnerID     string                     `json:"owner_id,omitempty"`
	OwnerLabel  string                     `json:"owner_label,omitempty"`
	Checks      []model.PersonalImageCheck `json:"checks,omitempty"`
}

func (s *Server) personalOwnerEnabled(owner uuid.UUID) bool {
	return s.PersonalImagesEnabled && (s.PersonalImagePilotOwner == uuid.Nil || owner == s.PersonalImagePilotOwner)
}

func (s *Server) personalInScope(p *model.PersonalImage) bool {
	return s.personalOwnerEnabled(p.OwnerID) && (s.PersonalImagePilotOwner == uuid.Nil ||
		(p.Pool == model.PoolCPU && p.Visibility == "private" && p.Source == "upload"))
}

func (s *Server) personalImagesEnabled(w http.ResponseWriter, r *http.Request) bool {
	if !s.PersonalImagesEnabled {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled").WithDetail("reason", "personal_images_disabled"))
		return false
	}
	if strings.TrimSpace(s.ImageStorage.URL) == "" {
		writeErr(w, r, model.NewError(model.CodeUnavailable, "personal image storage is unavailable").WithRetryable())
		return false
	}
	return true
}

func (s *Server) personalItemView(p *model.PersonalImage, admin bool) personalImageView {
	v := personalImageView{ID: p.ID.String(), Name: p.Name, Pool: string(p.Pool), Source: p.Source, Status: p.Status,
		Visibility: p.Visibility, Offset: p.Offset, SizeBytes: p.SizeBytes, CreatedAt: p.CreatedAt.UTC().Format(time.RFC3339),
		Digest: p.Digest, Reason: p.Reason, Environment: p.Environment, AllowPublic: p.AllowPublic}
	if p.Status == "pending" && p.ApprovedAt != nil {
		v.Status = "preparing"
	}
	if p.Status == "ready" || p.Jupyter {
		v.Jupyter = &p.Jupyter
	}
	if p.Status == "uploading" && p.Offset > 0 {
		v.ChunkHashes = append([]string(nil), p.ChunkHashes...)
	}
	if admin {
		v.OwnerID = p.OwnerID.String()
		v.OwnerLabel = p.OwnerLabel
		v.Checks = p.Checks
	}
	return v
}

func (s *Server) handlePersonalCapabilities(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	reg := s.PersonalImagesRegistries
	if reg == nil || s.PersonalImagePilotOwner != uuid.Nil {
		reg = []string{}
	}
	writeJSON(w, http.StatusOK, map[string]any{"enabled": s.personalOwnerEnabled(id.SubjectID),
		"review_enabled": s.PersonalImagesEnabled && id.IsAdmin,
		"upload_enabled": s.personalOwnerEnabled(id.SubjectID) && strings.TrimSpace(s.ImageStorage.URL) != "",
		"private_only":   s.PersonalImagePilotOwner != uuid.Nil,
		"cpu_only":       s.PersonalImagePilotOwner != uuid.Nil, "chunk_bytes": artifact.ChunkBytes,
		"max_bytes": s.PersonalImagesMaxBytes, "registries": reg})
}

func (s *Server) validateRegistryReference(ref string) bool {
	if ref == "" || strings.ContainsAny(ref, " \t\r\n") || strings.Contains(ref, "://") {
		return false
	}
	for _, prefix := range s.PersonalImagesRegistries {
		if prefix != "" && strings.HasPrefix(ref, prefix) {
			return true
		}
	}
	return false
}

func (s *Server) handleCreatePersonalImage(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.personalImagesEnabled(w, r) {
		return
	}
	var body personalImageCreate
	if !readRequestObject(w, r, &body) {
		return
	}
	body.Name = strings.TrimSpace(body.Name)
	if body.Name == "" || len(body.Name) > 200 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "name is required (max 200)"))
		return
	}
	if s.PersonalImagePilotOwner != uuid.Nil && (body.AllowPublic || body.Pool != string(model.PoolCPU) || body.Source != "upload") {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "pilot accepts private CPU uploads only"))
		return
	}
	if body.Pool != string(model.PoolCPU) && body.Pool != string(model.PoolGPUStandard) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "pool must be cpu or gpu-standard"))
		return
	}
	if body.Source != "upload" && body.Source != "registry" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "source must be upload or registry"))
		return
	}
	if body.Source == "upload" {
		if body.SizeBytes <= 0 || (s.PersonalImagesMaxBytes > 0 && body.SizeBytes > s.PersonalImagesMaxBytes) {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "positive size_bytes within max_bytes is required"))
			return
		}
	} else {
		body.Reference = strings.TrimSpace(body.Reference)
		if !s.validateRegistryReference(body.Reference) {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "reference is not an allowed registry reference"))
			return
		}
		if body.SizeBytes < 0 || (s.PersonalImagesMaxBytes > 0 && body.SizeBytes > s.PersonalImagesMaxBytes) {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid size_bytes"))
			return
		}
	}
	p, err := s.Store.CreatePersonalImage(r.Context(), store.PersonalImageCreateInput{OwnerID: id.SubjectID, Name: body.Name,
		Pool: model.PoolID(body.Pool), Source: body.Source, Reference: body.Reference, SizeBytes: body.SizeBytes, AllowPublic: body.AllowPublic, Now: s.now()})
	if err != nil {
		writeErr(w, r, err)
		return
	}

	receipt, err := s.ImageStorage.Create(r.Context(), p)
	if err == nil {
		err = receipt.Validate(p)
	}
	if err != nil {
		// Only discard the initial reservation. A concurrent owner action wins.
		cleanup, cancel := context.WithTimeout(context.WithoutCancel(r.Context()), 2*time.Second)
		defer cancel()
		if cleanupErr := s.Store.DiscardImageReservation(cleanup, p); cleanupErr != nil {
			writeErr(w, r, cleanupErr)
			return
		}
		writeImageStoreError(w, r, err)
		return
	}
	p, err = s.Store.RecordArtifact(r.Context(), p, receipt, s.now())
	if err != nil {
		writeImageError(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, s.personalItemView(p, false))
}

func writeImageStoreError(w http.ResponseWriter, r *http.Request, err error) {
	var remote *artifact.HTTPError
	if errors.As(err, &remote) {
		switch remote.Status {
		case http.StatusConflict:
			writeErr(w, r, model.NewError(model.CodeConflict, "image store state changed"))
			return
		case http.StatusBadRequest, http.StatusRequestEntityTooLarge, http.StatusUnprocessableEntity:
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "image store rejected this request"))
			return
		}
	}
	writeErr(w, r, model.NewError(model.CodeUnavailable, "personal image storage is unavailable").WithRetryable())
}

func writeImageError(w http.ResponseWriter, r *http.Request, err error) {
	if errors.Is(err, artifact.ErrResponse) {
		writeImageStoreError(w, r, err)
		return
	}
	writeErr(w, r, err)
}

func (s *Server) ownedImage(w http.ResponseWriter, r *http.Request, id *auth.Identity) *model.PersonalImage {
	if !s.personalOwnerEnabled(id.SubjectID) {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled"))
		return nil
	}
	imageID, err := uuid.Parse(r.PathValue("id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return nil
	}
	p, err := s.Store.GetPersonalImageForOwner(r.Context(), imageID, id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return nil
	}
	if p == nil || !s.personalInScope(p) {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return nil
	}
	return p
}

// A bounded best-effort refresh keeps ready and closed records usable even
// when storage is offline. Read the decision again after a failed round trip.
func (s *Server) refreshImage(ctx, poll context.Context, p *model.PersonalImage) (*model.PersonalImage, error) {
	if !artifact.CanPoll(p) || s.ImageStorage.URL == "" || poll.Err() != nil {
		return p, nil
	}
	receipt, err := s.ImageStorage.Get(poll, p.ID)
	if err == nil {
		updated, err := s.Store.RecordArtifact(ctx, p, receipt, s.now())
		if !errors.Is(err, artifact.ErrResponse) {
			return updated, err
		}
	}
	return s.Store.GetPersonalImageForOwner(ctx, p.ID, p.OwnerID)
}

func (s *Server) handleListMyPersonalImages(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	items, err := s.Store.ListPersonalImages(r.Context(), &id.SubjectID, false)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	poll, cancel := context.WithTimeout(r.Context(), 2*time.Second)
	defer cancel()
	out := make([]personalImageView, 0, len(items))
	for i := range items {
		if !s.personalInScope(&items[i]) {
			continue
		}
		p, err := s.refreshImage(r.Context(), poll, &items[i])
		if err != nil {
			writeErr(w, r, err)
			return
		}
		if p != nil && s.personalInScope(p) {
			out = append(out, s.personalItemView(p, false))
		}
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": out})
}

func (s *Server) handleGetPersonalImage(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	p := s.ownedImage(w, r, id)
	if p == nil {
		return
	}
	poll, cancel := context.WithTimeout(r.Context(), 2*time.Second)
	defer cancel()
	p, err := s.refreshImage(r.Context(), poll, p)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if p == nil || !s.personalInScope(p) {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	writeJSON(w, http.StatusOK, s.personalItemView(p, false))
}
