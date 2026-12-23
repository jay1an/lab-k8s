package httpapi

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"sort"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

var personalDigestRE = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)
var personalChunkRE = regexp.MustCompile(`^[0-9a-f]{64}$`)
var personalRefRE = regexp.MustCompile(`^lab\.local/personal@sha256:[0-9a-f]{64}$`)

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
	if strings.TrimSpace(s.PersonalImagesW3URL) == "" {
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
		"upload_enabled": s.personalOwnerEnabled(id.SubjectID) && strings.TrimSpace(s.PersonalImagesW3URL) != "",
		"private_only":   s.PersonalImagePilotOwner != uuid.Nil,
		"cpu_only":       s.PersonalImagePilotOwner != uuid.Nil, "chunk_bytes": int64(8 << 20),
		"max_bytes": s.PersonalImagesMaxBytes, "registries": reg})
}

func (s *Server) validateRegistryReference(ref string) bool {
	if ref == "" || strings.ContainsAny(ref, " \t\r\n") || strings.Contains(ref, "://") {
		return false
	}
	for _, prefix := range s.PersonalImagesRegistries {
		if strings.HasPrefix(ref, prefix) {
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
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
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
		if s.PersonalImagesMaxBytes > 0 && body.SizeBytes > s.PersonalImagesMaxBytes {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "size_bytes exceeds max_bytes"))
			return
		}
	}
	p, err := s.Store.CreatePersonalImage(r.Context(), store.PersonalImageCreateInput{OwnerID: id.SubjectID, Name: body.Name,
		Pool: model.PoolID(body.Pool), Source: body.Source, Reference: body.Reference, SizeBytes: body.SizeBytes, AllowPublic: body.AllowPublic, Now: s.now()})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	remote, err := s.personalW3PutRoot(r.Context(), p)
	if err != nil {
		_ = s.Store.DeletePersonalImage(r.Context(), p.ID)
		writeErr(w, r, model.NewError(model.CodeUnavailable, "personal image storage is unavailable").WithRetryable())
		return
	}
	p, err = s.syncPersonalFromW3(r.Context(), p, remote)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, s.personalItemView(p, false))
}

func (s *Server) handleListMyPersonalImages(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.PersonalImagesEnabled {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled"))
		return
	}
	items, err := s.Store.ListPersonalImages(r.Context(), &id.SubjectID, false)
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
		if s.PersonalImagesW3URL != "" {
			if remote, e := s.personalW3Get(r.Context(), p.ID); e == nil {
				if synced, err := s.syncPersonalFromW3(r.Context(), p, remote); err == nil && synced != nil {
					p = synced
				}
			}
		}
		out = append(out, s.personalItemView(p, false))
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": out})
}

func (s *Server) handleGetPersonalImage(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.PersonalImagesEnabled {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled"))
		return
	}
	imageID, err := uuid.Parse(r.PathValue("id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	p, err := s.Store.GetPersonalImageForOwner(r.Context(), imageID, id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if p == nil || !s.personalInScope(p) {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	if s.PersonalImagesW3URL != "" {
		if remote, e := s.personalW3Get(r.Context(), p.ID); e == nil {
			if synced, err := s.syncPersonalFromW3(r.Context(), p, remote); err == nil && synced != nil {
				p = synced
			}
		}
	}
	writeJSON(w, http.StatusOK, s.personalItemView(p, false))
}

func (s *Server) handlePersonalChunk(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.personalImagesEnabled(w, r) {
		return
	}
	imageID, err := uuid.Parse(r.PathValue("id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid id"))
		return
	}
	p, err := s.Store.GetPersonalImageForOwner(r.Context(), imageID, id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if p == nil || !s.personalInScope(p) {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	if p.Source != "upload" || p.Status != "uploading" {
		writeErr(w, r, model.NewError(model.CodeConflict, "image is not accepting upload chunks"))
		return
	}
	offset, err := parseOffset(r.URL.Query().Get("offset"))
	if err != nil || offset < 0 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "offset must be a non-negative integer"))
		return
	}
	chunkMax := int64(8 << 20)
	if offset+chunkMax > p.SizeBytes && offset < p.SizeBytes {
		chunkMax = p.SizeBytes - offset
	}
	raw, err := io.ReadAll(io.LimitReader(r.Body, chunkMax+1))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "cannot read chunk"))
		return
	}
	if int64(len(raw)) > chunkMax {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "chunk exceeds 8 MiB"))
		return
	}
	if len(raw) == 0 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "chunk is empty"))
		return
	}
	if offset+int64(len(raw)) > p.SizeBytes {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "chunk exceeds declared size"))
		return
	}
	header := strings.ToLower(strings.TrimSpace(r.Header.Get("X-Chunk-SHA256")))
	if !personalChunkRE.MatchString(header) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "X-Chunk-SHA256 must be 64 lowercase hex"))
		return
	}
	sum := sha256.Sum256(raw)
	if hex.EncodeToString(sum[:]) != header {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "chunk digest mismatch"))
		return
	}
	remote, err := s.personalW3Chunk(r.Context(), p, offset, header, raw)
	if err != nil {
		s.writePersonalW3Error(w, r, err)
		return
	}
	newOffset, _ := parseOffset(remote["offset"])
	if remote["offset"] == nil {
		newOffset = offset + int64(len(raw))
	}
	hashes := append([]string(nil), p.ChunkHashes...)
	if offset == p.Offset {
		hashes = append(hashes, header)
	}
	if _, err := s.Store.UpdatePersonalImageIf(r.Context(), p.ID, "uploading", map[string]any{"offset_bytes": newOffset, "chunk_hashes": mustJSON(hashes), "updated_at": s.now()}); err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"offset": newOffset})
}

func parseOffset(v any) (int64, error) {
	switch x := v.(type) {
	case string:
		if x == "" {
			return 0, errors.New("empty")
		}
		var n int64
		_, err := fmt.Sscan(x, &n)
		return n, err
	case float64:
		return int64(x), nil
	case int64:
		return x, nil
	case int:
		return int64(x), nil
	case nil:
		return 0, errors.New("missing")
	}
	return 0, errors.New("invalid offset")
}

func (s *Server) handlePersonalComplete(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.personalImagesEnabled(w, r) {
		return
	}
	imageID, err := uuid.Parse(r.PathValue("id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	p, err := s.Store.GetPersonalImageForOwner(r.Context(), imageID, id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if p == nil || !s.personalInScope(p) {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	if p.Source != "upload" {
		writeErr(w, r, model.NewError(model.CodeConflict, "image is not an upload"))
		return
	}
	if p.Status != "uploading" {
		switch p.Status {
		case "checking", "pending", "preparing", "ready":
			writeJSON(w, http.StatusOK, s.personalItemView(p, false))
			return
		}
		writeErr(w, r, model.NewError(model.CodeConflict, "image is not uploading"))
		return
	}
	remote, err := s.personalW3Action(r.Context(), p.ID, "complete", nil)
	if err != nil {
		s.writePersonalW3Error(w, r, err)
		return
	}
	if p, err = s.syncPersonalFromW3(r.Context(), p, remote); err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, s.personalItemView(p, false))
}

func (s *Server) handlePersonalRetry(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.personalImagesEnabled(w, r) {
		return
	}
	imageID, err := uuid.Parse(r.PathValue("id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	p, err := s.Store.GetPersonalImageForOwner(r.Context(), imageID, id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if p == nil || !s.personalInScope(p) {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	if p.Status != "failed" {
		writeErr(w, r, model.NewError(model.CodeConflict, "only failed images can be retried"))
		return
	}
	remote, werr := s.personalW3Get(r.Context(), p.ID)
	if werr != nil {
		s.writePersonalW3Error(w, r, werr)
		return
	}
	fields := map[string]any{"reason": "", "checks": mustJSON([]model.PersonalImageCheck{}), "jupyter": false, "environment": "", "image_ref": "", "visibility": "private", "allow_public": false, "approved_by": nil, "approved_at": nil, "published_at": nil, "updated_at": s.now()}
	status := "checking"
	if remoteString(remote, "status") == "verified" {
		// Static verification remains valid: requeue probe on the fixed digest
		// and require a fresh human approval. Never call W3 retry here.
		fields["status"] = "checking"
		if p.Source == "upload" {
			fields["offset_bytes"] = p.SizeBytes
		}
		if _, err := s.Store.UpdatePersonalImageIf(r.Context(), p.ID, "failed", fields); err != nil {
			writeErr(w, r, err)
			return
		}
		if err := s.Store.EnsureProbeJob(r.Context(), p.ID, p.Digest, p.Pool, s.now()); err != nil {
			writeErr(w, r, err)
			return
		}
		p, _ = s.Store.GetPersonalImage(r.Context(), p.ID)
		writeJSON(w, http.StatusOK, s.personalItemView(p, false))
		return
	}
	if p.Source == "upload" {
		status = "uploading"
	}
	if _, err := s.personalW3Action(r.Context(), p.ID, "retry", nil); err != nil {
		s.writePersonalW3Error(w, r, err)
		return
	}
	fields["status"] = status
	fields["offset_bytes"] = 0
	fields["chunk_hashes"] = mustJSON([]string{})
	if _, err := s.Store.UpdatePersonalImageIf(r.Context(), p.ID, "failed", fields); err != nil {
		writeErr(w, r, err)
		return
	}
	p, _ = s.Store.GetPersonalImage(r.Context(), p.ID)
	writeJSON(w, http.StatusOK, s.personalItemView(p, false))
}

func (s *Server) handlePersonalRevoke(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.personalOwnerEnabled(id.SubjectID) {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled"))
		return
	}
	imageID, err := uuid.Parse(r.PathValue("id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	p, err := s.Store.GetPersonalImageForOwner(r.Context(), imageID, id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if p == nil || !s.personalInScope(p) {
		writeErr(w, r, model.NewError(model.CodeNotFound, "personal image not found"))
		return
	}
	if p.Status == "revoked" {
		writeJSON(w, http.StatusOK, s.personalItemView(p, false))
		return
	}
	if p.Status == "ready" && p.Visibility == "public" {
		writeErr(w, r, model.NewError(model.CodeConflict, "public images are revoked by an administrator"))
		return
	}
	if strings.TrimSpace(s.PersonalImagesW3URL) != "" {
		_, _ = s.personalW3Action(r.Context(), p.ID, "revoke", nil)
	}
	if ok, err := s.Store.UpdatePersonalImageIf(r.Context(), p.ID, p.Status, map[string]any{"status": "revoked", "reason": "revoked_by_owner", "revoked_at": s.now(), "updated_at": s.now()}); err != nil {
		writeErr(w, r, err)
		return
	} else if !ok {
		writeErr(w, r, model.NewError(model.CodeConflict, "personal image changed concurrently"))
		return
	}
	p, _ = s.Store.GetPersonalImage(r.Context(), p.ID)
	writeJSON(w, http.StatusOK, s.personalItemView(p, false))
}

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
		if sub, err := s.Store.GetSubject(r.Context(), p.OwnerID); err == nil && sub != nil {
			p.OwnerLabel = sub.DisplayName
			if p.OwnerLabel == "" {
				p.OwnerLabel = sub.Username
			}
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
		if !s.PersonalImagesEnabled || (action != "revoke" && strings.TrimSpace(s.PersonalImagesW3URL) == "") {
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
		_ = json.NewDecoder(r.Body).Decode(&body)
		body.Digest = strings.TrimSpace(body.Digest)
		body.Reason = strings.TrimSpace(body.Reason)
		switch action {
		case "approve":
			if p.Status != "pending" || p.Digest == "" || body.Digest != p.Digest || !personalDigestRE.MatchString(body.Digest) {
				writeErr(w, r, model.NewError(model.CodeConflict, "image is not a verified pending artifact with matching digest"))
				return
			}
			if len(p.Checks) == 0 {
				writeErr(w, r, model.NewError(model.CodeConflict, "image has no passing checks"))
				return
			}
			for _, c := range p.Checks {
				if !c.OK {
					writeErr(w, r, model.NewError(model.CodeConflict, "image checks are not all passing"))
					return
				}
			}
			if p.Visibility != "private" {
				writeErr(w, r, model.NewError(model.CodeConflict, "approval is private only"))
				return
			}
			if p, err = s.Store.ApprovePersonalImage(r.Context(), p.ID, id.SubjectID, body.Digest, body.Reason, s.now()); err != nil {
				writeErr(w, r, err)
				return
			}
		case "reject":
			if body.Reason == "" {
				writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason is required"))
				return
			}
			if p.Status == "ready" || p.Status == "rejected" || p.Status == "revoked" {
				writeErr(w, r, model.NewError(model.CodeConflict, "image cannot be rejected"))
				return
			}
			if strings.TrimSpace(s.PersonalImagesW3URL) != "" {
				_, _ = s.personalW3Action(r.Context(), p.ID, "revoke", nil)
			}
			if ok, err := s.Store.UpdatePersonalImageIf(r.Context(), p.ID, p.Status, map[string]any{"status": "rejected", "reason": body.Reason, "updated_at": s.now()}); err != nil {
				writeErr(w, r, err)
				return
			} else if !ok {
				writeErr(w, r, model.NewError(model.CodeConflict, "personal image changed concurrently"))
				return
			}
			p, _ = s.Store.GetPersonalImage(r.Context(), p.ID)
		case "publish":
			if body.Reason == "" {
				body.Reason = "publish"
			}
			if p.Status != "ready" || !p.AllowPublic || p.Digest == "" || body.Digest != p.Digest {
				writeErr(w, r, model.NewError(model.CodeConflict, "only a ready owner-consented image with matching digest may be published"))
				return
			}
			if body.Reason == "" {
				writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason is required"))
				return
			}
			if ok, err := s.Store.UpdatePersonalImageIf(r.Context(), p.ID, "ready", map[string]any{"visibility": "public", "published_at": s.now(), "reason": body.Reason, "updated_at": s.now()}); err != nil {
				writeErr(w, r, err)
				return
			} else if !ok {
				writeErr(w, r, model.NewError(model.CodeConflict, "personal image changed concurrently"))
				return
			}
			p, _ = s.Store.GetPersonalImage(r.Context(), p.ID)
		case "revoke":
			if body.Reason == "" {
				writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason is required"))
				return
			}
			if strings.TrimSpace(s.PersonalImagesW3URL) != "" {
				_, _ = s.personalW3Action(r.Context(), p.ID, "revoke", nil)
			}
			if ok, err := s.Store.UpdatePersonalImageIf(r.Context(), p.ID, p.Status, map[string]any{"status": "revoked", "reason": body.Reason, "revoked_at": s.now(), "updated_at": s.now(), "visibility": "private"}); err != nil {
				writeErr(w, r, err)
				return
			} else if !ok {
				writeErr(w, r, model.NewError(model.CodeConflict, "personal image changed concurrently"))
				return
			}
			p, _ = s.Store.GetPersonalImage(r.Context(), p.ID)
		}
		writeJSON(w, http.StatusOK, s.personalItemView(p, true))
	}
}

func mustJSON(v any) []byte { b, _ := json.Marshal(v); return b }

// --- W3 artifact gateway ----------------------------------------------------

type personalW3Client struct{}

type personalW3Error struct {
	Status int
	Code   int
	Body   string
}

func (e *personalW3Error) Error() string {
	return fmt.Sprintf("W3 artifact error %d: %s", e.Status, e.Body)
}

func (s *Server) w3Request(ctx context.Context, method, path string, body io.Reader, contentType string) (int, []byte, error) {
	req, err := http.NewRequestWithContext(ctx, method, strings.TrimRight(s.PersonalImagesW3URL, "/")+path, body)
	if err != nil {
		return 0, nil, err
	}
	if contentType != "" {
		req.Header.Set("Content-Type", contentType)
	}
	if s.PersonalImagesW3Token != "" {
		req.Header.Set("Authorization", "Bearer "+s.PersonalImagesW3Token)
	}
	resp, err := (&http.Client{Timeout: 30 * time.Second}).Do(req)
	if err != nil {
		return 0, nil, &personalW3Error{Status: 503, Body: "unreachable"}
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	return resp.StatusCode, raw, nil
}

func (s *Server) personalW3PutRoot(ctx context.Context, p *model.PersonalImage) (map[string]any, error) {
	body := map[string]any{"owner_id": p.OwnerID.String(), "pool": p.Pool, "source": p.Source, "size_bytes": p.SizeBytes}
	if p.Source == "registry" {
		body["reference"] = p.Reference
	}
	raw, _ := json.Marshal(body)
	status, out, err := s.w3Request(ctx, http.MethodPut, "/v1/artifacts/"+p.ID.String(), bytes.NewReader(raw), "application/json")
	if err != nil {
		return nil, err
	}
	if status != http.StatusOK && status != http.StatusCreated {
		return nil, &personalW3Error{Status: status, Body: string(out)}
	}
	var remote map[string]any
	if err := json.Unmarshal(out, &remote); err != nil {
		return nil, err
	}
	return remote, nil
}

func (s *Server) personalW3Get(ctx context.Context, id uuid.UUID) (map[string]any, error) {
	status, out, err := s.w3Request(ctx, http.MethodGet, "/v1/artifacts/"+id.String(), nil, "")
	if err != nil {
		return nil, err
	}
	if status != http.StatusOK {
		return nil, &personalW3Error{Status: status, Body: string(out)}
	}
	var remote map[string]any
	if err := json.Unmarshal(out, &remote); err != nil {
		return nil, err
	}
	return remote, nil
}

func (s *Server) personalW3Chunk(ctx context.Context, p *model.PersonalImage, offset int64, hash string, raw []byte) (map[string]any, error) {
	path := "/v1/artifacts/" + p.ID.String() + "/chunks?offset=" + fmt.Sprintf("%d", offset)
	req, err := http.NewRequestWithContext(ctx, http.MethodPut, strings.TrimRight(s.PersonalImagesW3URL, "/")+path, bytes.NewReader(raw))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/octet-stream")
	req.Header.Set("X-Chunk-SHA256", hash)
	if s.PersonalImagesW3Token != "" {
		req.Header.Set("Authorization", "Bearer "+s.PersonalImagesW3Token)
	}
	resp, err := (&http.Client{Timeout: 60 * time.Second}).Do(req)
	if err != nil {
		return nil, &personalW3Error{Status: 503, Body: "unreachable"}
	}
	defer resp.Body.Close()
	out, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode != http.StatusOK {
		return nil, &personalW3Error{Status: resp.StatusCode, Body: string(out)}
	}
	var remote map[string]any
	if err := json.Unmarshal(out, &remote); err != nil {
		return nil, err
	}
	return remote, nil
}

func (s *Server) personalW3Action(ctx context.Context, id uuid.UUID, action string, body any) (map[string]any, error) {
	var raw []byte
	if body != nil {
		raw, _ = json.Marshal(body)
	}
	status, out, err := s.w3Request(ctx, http.MethodPost, "/v1/artifacts/"+id.String()+"/"+action, bytes.NewReader(raw), "application/json")
	if err != nil {
		return nil, err
	}
	if status != http.StatusOK {
		return nil, &personalW3Error{Status: status, Body: string(out)}
	}
	var remote map[string]any
	if err := json.Unmarshal(out, &remote); err != nil {
		return nil, err
	}
	return remote, nil
}

func (s *Server) writePersonalW3Error(w http.ResponseWriter, r *http.Request, err error) {
	var we *personalW3Error
	if errors.As(err, &we) {
		code := model.CodeUnavailable
		if we.Status == 409 {
			code = model.CodeConflict
		}
		if we.Status == 400 || we.Status == 422 {
			code = model.CodeValidationFailed
		}
		writeErr(w, r, model.NewError(code, "personal image storage rejected the request"))
		return
	}
	writeErr(w, r, model.NewError(model.CodeUnavailable, "personal image storage is unavailable").WithRetryable())
}

func remoteString(m map[string]any, key string) string { v, _ := m[key].(string); return v }
func remoteInt(m map[string]any, key string) int64     { v, _ := m[key].(float64); return int64(v) }

func (s *Server) syncPersonalFromW3(ctx context.Context, p *model.PersonalImage, remote map[string]any) (*model.PersonalImage, error) {
	if p == nil || remote == nil {
		return p, nil
	}
	// Static artifact sync only advances uploading/checking. It must never
	// overwrite a probe conclusion, approval, Jupyter result or revocation.
	if p.Status != "uploading" && p.Status != "checking" {
		return p, nil
	}
	fields := map[string]any{"updated_at": s.now()}
	if v := remoteString(remote, "digest"); v != "" {
		fields["digest"] = v
	}
	if v, ok := remote["offset"]; ok {
		if n, err := parseOffset(v); err == nil {
			fields["offset_bytes"] = n
		}
	}
	if v, ok := remote["size_bytes"]; ok {
		if n, err := parseOffset(v); err == nil {
			fields["size_bytes"] = n
		}
	}
	if v := remoteString(remote, "reason"); v != "" {
		fields["reason"] = v
	}
	if v, ok := remote["jupyter"].(bool); ok {
		fields["jupyter"] = v
	}
	if v := remoteString(remote, "image_ref"); v != "" {
		fields["image_ref"] = v
	}
	if checks, ok := remote["checks"]; ok {
		if b, err := json.Marshal(checks); err == nil {
			fields["checks"] = b
		}
	}
	if hashes, ok := remote["chunk_hashes"]; ok {
		if b, err := json.Marshal(hashes); err == nil {
			fields["chunk_hashes"] = b
		}
	}
	status := remoteString(remote, "status")
	switch status {
	case "uploading":
		if p.Status == "uploading" || p.Status == "checking" {
			fields["status"] = "uploading"
		}
	case "checking":
		if p.Status != "revoked" && p.Status != "rejected" && p.Status != "failed" {
			fields["status"] = "checking"
		}
	case "verified":
		if p.Status == "uploading" || p.Status == "checking" {
			fields["status"] = "checking"
			fields["reason"] = ""
		}
	case "failed":
		if p.Status != "revoked" {
			fields["status"] = "failed"
		}
	case "revoked":
		fields["status"] = "revoked"
	}
	if err := s.Store.UpdatePersonalImage(ctx, p.ID, fields); err != nil {
		return p, err
	}
	fresh, _ := s.Store.GetPersonalImage(ctx, p.ID)
	if fresh != nil && fresh.Status == "checking" && fresh.Digest != "" {
		_ = s.Store.EnsureProbeJob(ctx, fresh.ID, fresh.Digest, fresh.Pool, s.now())
	}
	return fresh, nil
}

// handlePersonalJob permits the controlled W1 executor to read its current
// lease only when action/digest/stage still match.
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

// keep deterministic sorting/imports used by future extensions
var _ = sort.Strings
var _ = url.PathEscape
var _ = personalW3Client{}
