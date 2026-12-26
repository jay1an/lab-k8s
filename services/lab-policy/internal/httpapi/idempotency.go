package httpapi

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"net/http"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type responseRecorder struct {
	header http.Header
	status int
	body   bytes.Buffer
}

func newRecorder() *responseRecorder            { return &responseRecorder{header: http.Header{}} }
func (r *responseRecorder) Header() http.Header { return r.header }
func (r *responseRecorder) WriteHeader(status int) {
	if r.status == 0 {
		r.status = status
	}
}
func (r *responseRecorder) Write(p []byte) (int, error) {
	if r.status == 0 {
		r.status = http.StatusOK
	}
	return r.body.Write(p)
}

// idempotent serializes and persists public writes with Idempotency-Key.
func (s *Server) idempotent(h func(http.ResponseWriter, *http.Request, *auth.Identity)) func(http.ResponseWriter, *http.Request, *auth.Identity) {
	return func(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
		key := r.Header.Get("Idempotency-Key")
		// The ingest service persists per-image completion and chunk
		// hashes under its object lock. Recheck current owner and status
		// on retries, without buffering a second copy or caching a 503.
		if key == "" || !isUnsafe(r.Method) || r.Pattern == personalChunkRoute || r.Pattern == personalCompleteRoute {
			h(w, r, id)
			return
		}
		body, err := io.ReadAll(r.Body)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "cannot read body"))
			return
		}
		r.Body = io.NopCloser(bytes.NewReader(body))
		sum := sha256.Sum256(body)
		hash := hex.EncodeToString(sum[:])
		scoped := id.SubjectID.String() + "|" + key
		path := r.URL.RequestURI()
		release, err := s.Store.IdempotencyLock(r.Context(), scoped)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeUnavailable, "idempotency lock unavailable").WithRetryable())
			return
		}
		defer release()
		if status, stored, err := s.Store.IdempotencyLookup(r.Context(), scoped, r.Method, path, hash); err == nil {
			w.Header().Set("Idempotency-Replayed", "true")
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(status)
			_, _ = w.Write(stored)
			return
		} else if !errors.Is(err, store.ErrNotFound) {
			writeErr(w, r, err)
			return
		}
		rec := newRecorder()
		h(rec, r, id)
		if rec.status == 0 {
			rec.status = http.StatusOK
		}
		if err := s.Store.IdempotencyStore(r.Context(), scoped, r.Method, path, hash, rec.status, rec.body.Bytes()); err != nil {
			writeErr(w, r, model.NewError(model.CodeUnavailable, "could not persist idempotent response").WithRetryable())
			return
		}
		for k, values := range rec.header {
			for _, v := range values {
				w.Header().Add(k, v)
			}
		}
		w.WriteHeader(rec.status)
		_, _ = w.Write(rec.body.Bytes())
	}
}
