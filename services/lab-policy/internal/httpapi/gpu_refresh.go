package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"time"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

func (s *Server) handleRefreshGPUType(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		Total         *int      `json:"total"`
		CapacityKnown bool      `json:"capacity_known"`
		ObservedAt    time.Time `json:"observed_at"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if body.ObservedAt.IsZero() || time.Since(body.ObservedAt) < 0 || time.Since(body.ObservedAt) > 10*time.Minute ||
		(body.CapacityKnown && (body.Total == nil || *body.Total < 0)) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "recent observed_at and non-negative total are required"))
		return
	}
	gt, err := s.Store.RefreshGPUTypeObserved(r.Context(), r.PathValue("type_id"), body.Total, body.CapacityKnown, body.ObservedAt, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, gt)
}

// StartGPURefresh runs the minimal trusted inventory pump. It is disabled when
// interval is zero or Resources is not configured; source failures never stop
// the CPU/policy service and never clear holds.
func (s *Server) StartGPURefresh(ctx context.Context, interval time.Duration) {
	if interval <= 0 || s.Resources == nil {
		return
	}
	history := s.historyRecorder(ctx)
	run := func() {
		raw, err := s.Resources.Snapshot(ctx)
		at := s.now()
		if err != nil {
			s.Store.DiscardGPUActivity(at)
			history(at, nil)
			s.Logger.Warn("gpu inventory refresh failed", "err", err)
			return
		}
		if _, err := s.Store.RefreshGPUFromSnapshot(ctx, raw, at); err != nil {
			s.Logger.Warn("gpu inventory refresh rejected", "err", err)
			history(at, nil)
			return
		}
		history(at, raw)
	}
	// Set up before serving requests. Keep one pending refresh, including if
	// attestation arrives while the previous inventory read is in flight.
	wake := make(chan struct{}, 1)
	s.gpuRefresh = wake
	go func() {
		run()
		ticker := time.NewTicker(interval)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
			case <-wake:
				ticker.Reset(interval)
			}
			run()
		}
	}()
}

func (s *Server) handleRefreshGPUFromResources(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	if s.Resources == nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable, "resources reader is not configured").WithRetryable())
		return
	}
	raw, err := s.Resources.Snapshot(r.Context())
	if err != nil {
		s.Store.DiscardGPUActivity(s.now())
		writeErr(w, r, model.NewError(model.CodeUnavailable, "resources snapshot unavailable").WithRetryable())
		return
	}
	out, err := s.Store.RefreshGPUFromSnapshot(r.Context(), raw, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"types": out})
}
