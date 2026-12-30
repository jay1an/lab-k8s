package httpapi

import (
	"context"
	"net/http"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

// The validated snapshot still contains private runtime evidence. Always
// project it to the appropriate audience before writing a response.
func (s *Server) readResourceSnapshot(ctx context.Context) (*resourceSnapshot, error) {
	if s.Resources == nil {
		return nil, model.NewError(model.CodeUnavailable,
			"the resource service is not configured").WithDetail("reason", "resources_not_configured")
	}
	raw, err := s.Resources.Snapshot(ctx)
	if err != nil {
		s.Logger.Warn("resource snapshot failed", "err", err)
		return nil, mapReaderError(err)
	}
	return s.decodeResourceSnapshot(raw)
}

func (s *Server) decodeResourceSnapshot(raw []byte) (*resourceSnapshot, error) {
	if err := checkSnapshotPresence(raw); err != nil {
		s.Logger.Warn("resource snapshot rejected", "err", err)
		return nil, mapReaderError(err)
	}
	var snap resourceSnapshot
	if err := decodeStrict(raw, &snap); err != nil {
		s.Logger.Warn("resource snapshot decode failed", "err", err, "bytes", len(raw))
		return nil, mapReaderError(err)
	}
	if err := s.validateSnapshot(&snap); err != nil {
		s.Logger.Warn("resource snapshot invalid", "err", err)
		return nil, mapReaderError(err)
	}
	return &snap, nil
}

func (s *Server) handleResourcesSnapshot(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	snap, err := s.readResourceSnapshot(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	// Pod/workspace/build/reservation ownership is internal evidence used by
	// GPU capacity accounting; the public page returns only node aggregates.
	s.decorateGPUAssignments(r.Context(), snap, id)
	for i := range snap.Nodes {
		// Scheduling labels are used for internal inventory validation only.
		snap.Nodes[i].Labels = nil
		snap.Nodes[i].GPUPods = nil
		snap.Nodes[i].GPUAssignment = nil
		for j := range snap.Nodes[i].GPUDevices {
			d := &snap.Nodes[i].GPUDevices[j]
			if r.Header.Get("X-Lab-GPU-Details") != "1" || !d.Details.Valid() {
				d.Details = nil
			}
		}
	}
	writeJSON(w, http.StatusOK, snap)
}
