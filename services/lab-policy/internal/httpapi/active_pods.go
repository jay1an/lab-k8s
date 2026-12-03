package httpapi

import (
	"net/http"
	"strconv"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// handleActivePods is an internal runtime read: exact reservation/build/owner/
// namespace/revision -> Pod identities Policy still records as active.
func (s *Server) handleActivePods(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	noStore(w)
	wsID, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	q := r.URL.Query()
	owner, err := uuid.Parse(q.Get("owner_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "owner_id is required"))
		return
	}
	build, err := uuid.Parse(q.Get("build_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "build_id is required"))
		return
	}
	reservation, err := uuid.Parse(q.Get("reservation_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "reservation_id is required"))
		return
	}
	revision, err := strconv.ParseInt(q.Get("spec_revision"), 10, 64)
	if err != nil || revision < 1 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "spec_revision is required"))
		return
	}
	out, err := s.Store.ActivePodIdentities(r.Context(), store.ActivePodsQuery{
		WorkspaceID: wsID, CoderUserID: owner, Namespace: q.Get("namespace"),
		BuildID: build, ReservationID: reservation, SpecRevision: revision,
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, out)
}
