package httpapi

import (
	"net/http"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

// handleResourcesSnapshot serves the cluster inventory. Every authenticated
// user may read it; it carries no per-user data.
func (s *Server) handleResourcesSnapshot(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	if s.Resources == nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable,
			"the resource service is not configured").WithDetail("reason", "resources_not_configured"))
		return
	}
	raw, err := s.Resources.Snapshot(r.Context())
	if err != nil {
		s.Logger.Warn("resource snapshot failed", "err", err)
		writeErr(w, r, mapReaderError(err))
		return
	}
	if err := checkSnapshotPresence(raw); err != nil {
		s.Logger.Warn("resource snapshot rejected", "err", err)
		writeErr(w, r, mapReaderError(err))
		return
	}
	var snap resourceSnapshot
	if err := decodeStrict(raw, &snap); err != nil {
		s.Logger.Warn("resource snapshot decode failed", "err", err, "bytes", len(raw))
		writeErr(w, r, mapReaderError(err))
		return
	}
	if err := s.validateSnapshot(&snap); err != nil {
		s.Logger.Warn("resource snapshot invalid", "err", err)
		writeErr(w, r, mapReaderError(err))
		return
	}
	// Pod/workspace/build/reservation ownership is internal evidence used by
	// GPU capacity accounting; the public page returns only node aggregates.
	s.decorateGPUAssignments(r.Context(), &snap, id)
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
