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
	http.ResponseWriter
	status int
	body   bytes.Buffer
}

func (r *responseRecorder) WriteHeader(status int) {
	if r.status == 0 {
		r.status = status
	}
	r.ResponseWriter.WriteHeader(status)
}
func (r *responseRecorder) Write(p []byte) (int, error) {
	if r.status == 0 {
		r.status = http.StatusOK
	}
	r.body.Write(p)
	return r.ResponseWriter.Write(p)
}

// idempotent wraps a public handler when Idempotency-Key is present.
func (s *Server) idempotent(h func(http.ResponseWriter, *http.Request, *auth.Identity)) func(http.ResponseWriter, *http.Request, *auth.Identity) {
	return func(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
		key := r.Header.Get("Idempotency-Key")
		if key == "" || !isUnsafe(r.Method) {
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
		if status, stored, err := s.Store.IdempotencyLookup(r.Context(), scoped, r.Method, path, hash); err == nil {
			w.Header().Set("Idempotency-Replayed", "true")
			w.WriteHeader(status)
			_, _ = w.Write(stored)
			return
		} else if !errors.Is(err, store.ErrNotFound) {
			writeErr(w, r, err)
			return
		}
		rec := &responseRecorder{ResponseWriter: w}
		h(rec, r, id)
		if rec.status == 0 {
			rec.status = http.StatusOK
		}
		_ = s.Store.IdempotencyStore(r.Context(), scoped, r.Method, path, hash, rec.status, rec.body.Bytes())
	}
}
