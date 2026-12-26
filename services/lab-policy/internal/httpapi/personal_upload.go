package httpapi

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"io"
	"net/http"
	"net/url"
	"strconv"

	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

const (
	personalChunkRoute    = "PUT /api/v2/lab/platform/personal-images/{id}/chunks"
	personalCompleteRoute = "POST /api/v2/lab/platform/personal-images/{id}/complete"
)

// Offsets are canonical decimal byte positions, not general numbers.
// Bound them before adding the chunk length, including for a replay.
func readImageChunk(r *http.Request, size int64) (int64, string, []byte, error) {
	invalid := func(msg string) (int64, string, []byte, error) {
		return 0, "", nil, model.NewError(model.CodeValidationFailed, "%s", msg)
	}
	query, err := url.ParseQuery(r.URL.RawQuery)
	if err != nil || len(query["offset"]) != 1 {
		return invalid("exactly one offset is required")
	}
	value := query.Get("offset")
	offset, err := strconv.ParseInt(value, 10, 64)
	if err != nil || offset < 0 || offset >= size || offset%artifact.ChunkBytes != 0 || value != strconv.FormatInt(offset, 10) {
		return invalid("invalid upload chunk position")
	}
	header := r.Header.Get("X-Chunk-SHA256")
	if len(r.Header.Values("X-Chunk-SHA256")) != 1 || !artifact.ValidChunkHash(header) {
		return invalid("X-Chunk-SHA256 must be 64 lowercase hex characters")
	}
	length := min(int64(artifact.ChunkBytes), size-offset)
	if r.ContentLength >= 0 && r.ContentLength != length {
		return invalid("unexpected chunk size")
	}
	raw := make([]byte, length)
	if _, err := io.ReadFull(r.Body, raw); err != nil {
		return invalid("incomplete chunk")
	}
	var extra [1]byte
	if _, err := io.ReadFull(r.Body, extra[:]); err != io.EOF {
		return invalid("unexpected chunk size")
	}
	sum := sha256.Sum256(raw)
	if hex.EncodeToString(sum[:]) != header {
		return invalid("chunk digest mismatch")
	}
	return offset, header, raw, nil
}

func (s *Server) handlePersonalChunk(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.personalImagesEnabled(w, r) {
		return
	}
	p := s.ownedImage(w, r, id)
	if p == nil {
		return
	}
	if p.Source != "upload" || p.Status != "uploading" {
		writeErr(w, r, model.NewError(model.CodeConflict, "image is not accepting upload chunks"))
		return
	}
	offset, hash, raw, err := readImageChunk(r, p.SizeBytes)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	// A previous request (or another tab) may have committed this
	// chunk before its response arrived. Only acknowledge identical
	// content at this exact offset, under the current owner and status.
	if offset < p.Offset {
		if !matchesUploadedChunk(p, offset, hash) {
			writeErr(w, r, model.NewError(model.CodeConflict, "chunk differs from recorded content"))
			return
		}
		writeJSON(w, http.StatusOK, map[string]int64{"offset": p.Offset})
		return
	}
	next, err := s.ImageStorage.Chunk(r.Context(), p, offset, hash, raw)
	if err != nil {
		writeImageStoreError(w, r, err)
		return
	}
	advanced := false
	if next == offset+int64(len(raw)) && offset == p.Offset {
		advanced, err = s.Store.AppendImageChunk(r.Context(), p, offset, next, hash, s.now())
		if err != nil {
			writeErr(w, r, err)
			return
		}
	}
	if !advanced {
		next, err = s.reconcileUpload(r.Context(), p, next, offset, hash)
		if err != nil {
			writeImageError(w, r, err)
			return
		}
	}
	writeJSON(w, http.StatusOK, map[string]int64{"offset": next})
}

func matchesUploadedChunk(p *model.PersonalImage, offset int64, hash string) bool {
	index := offset / artifact.ChunkBytes
	end := offset + min(int64(artifact.ChunkBytes), p.SizeBytes-offset)
	return p.Offset >= end && index < int64(len(p.ChunkHashes)) && p.ChunkHashes[index] == hash
}

// Another tab or a request whose response got lost can already have moved
// the upload forward. Confirm its hashes before acknowledging the new offset.
func (s *Server) reconcileUpload(ctx context.Context, seen *model.PersonalImage, next, offset int64, hash string) (int64, error) {
	conflict := model.NewError(model.CodeConflict, "upload changed; refresh before resuming")
	p, err := s.Store.GetPersonalImageForOwner(ctx, seen.ID, seen.OwnerID)
	if err != nil {
		return 0, err
	}
	if p == nil || p.Status != "uploading" {
		return 0, conflict
	}
	if p.Offset < next {
		receipt, err := s.ImageStorage.Get(ctx, p.ID)
		if err != nil {
			return 0, artifact.ErrResponse
		}
		p, err = s.Store.RecordArtifact(ctx, p, receipt, s.now())
		if err != nil {
			return 0, err
		}
	}
	if p.Status != "uploading" || p.Offset < next || !matchesUploadedChunk(p, offset, hash) {
		return 0, conflict
	}
	return p.Offset, nil
}

func (s *Server) handlePersonalComplete(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.personalImagesEnabled(w, r) {
		return
	}
	p := s.ownedImage(w, r, id)
	if p == nil {
		return
	}
	if p.Source != "upload" {
		writeErr(w, r, model.NewError(model.CodeConflict, "image is not an upload"))
		return
	}
	switch p.Status {
	case "checking", "pending", "preparing", "ready":
		writeJSON(w, http.StatusOK, s.personalItemView(p, false))
		return
	case "uploading":
	default:
		writeErr(w, r, model.NewError(model.CodeConflict, "image is not uploading"))
		return
	}
	receipt, err := s.ImageStorage.Complete(r.Context(), p.ID)
	if err != nil {
		writeImageStoreError(w, r, err)
		return
	}
	if receipt.Status == "uploading" {
		writeImageStoreError(w, r, artifact.ErrResponse)
		return
	}
	p, err = s.Store.RecordArtifact(r.Context(), p, receipt, s.now())
	if err != nil {
		writeImageError(w, r, err)
		return
	}
	if p.Status == "uploading" {
		writeErr(w, r, model.NewError(model.CodeConflict, "upload changed; retry completion"))
		return
	}
	writeJSON(w, http.StatusOK, s.personalItemView(p, false))
}

func (s *Server) handlePersonalRetry(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.personalImagesEnabled(w, r) {
		return
	}
	p := s.ownedImage(w, r, id)
	if p == nil {
		return
	}
	if p.Status != "failed" {
		writeErr(w, r, model.NewError(model.CodeConflict, "only failed images can be retried"))
		return
	}
	// A static check may already be running after a lost HTTP response.
	// A failed runtime probe needs a new probe, not another upload.
	client := s.ImageStorage
	receipt, err := client.Get(r.Context(), p.ID)
	if err == nil {
		err = receipt.Validate(p)
	}
	if err == nil && receipt.Status == "failed" {
		receipt, err = client.Retry(r.Context(), p.ID)
	}
	if err != nil {
		writeImageStoreError(w, r, err)
		return
	}
	p, err = s.Store.RetryArtifact(r.Context(), p, receipt, s.now())
	if err != nil {
		writeImageError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, s.personalItemView(p, false))
}
