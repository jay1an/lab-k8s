package httpapi

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func modelNotFound() error {
	return model.NewError(model.CodeNotFound, "the object was not found")
}

func modelUnavailable(msg string) error {
	return model.NewError(model.CodeUnavailable, "%s", msg).WithRetryable()
}

func noStore(w http.ResponseWriter) {
	w.Header().Set("Cache-Control", "private, no-store")
}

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

// handleListWorkspaces returns only the verified caller's workspaces.
func (s *Server) handleListWorkspaces(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	limit := 20
	if v := r.URL.Query().Get("limit"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 1 || n > 100 {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "limit must be between 1 and 100"))
			return
		}
		limit = n
	}
	cursor := r.URL.Query().Get("cursor")
	if len(cursor) > 1024 || strings.ContainsAny(cursor, "\x00\r\n") {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "cursor is not valid"))
		return
	}
	if s.Workspaces == nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable,
			"the Coder access service is not configured").WithDetail("reason", "coder_access_not_configured"))
		return
	}
	raw, err := s.Workspaces.ListOwn(r.Context(), id.SubjectID, limit, cursor)
	if err != nil {
		s.Logger.Warn("workspace list failed", "err", err)
		writeErr(w, r, mapReaderError(err))
		return
	}
	if err := checkWorkspaceListPresence(raw); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	var list workspaceList
	if err := decodeStrict(raw, &list); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	if err := s.validateWorkspaceList(&list, id.SubjectID); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	info, _ := s.Workspaces.(WorkspaceBuildInfoReader)
	for i := range list.Items {
		it := &list.Items[i]
		if info == nil {
			continue
		}
		buildID, templateVersion, outdated, err := info.WorkspaceBuildInfoOwn(r.Context(), id.SubjectID, it.ID)
		if err != nil || buildID == uuid.Nil || templateVersion == uuid.Nil {
			continue
		}
		it.TemplateVersionID = &templateVersion
		it.TemplateOutdated = outdated
		b, err := s.Store.LatestBinding(r.Context(), it.ID)
		if err != nil || b == nil || b.CoderUserID != id.SubjectID || b.BuildID == nil ||
			*b.BuildID != buildID || b.TemplateVersionID != templateVersion {
			// A Coder stop build has a new ID while the registered binding is
			// still the stopped start build. Only expose released history when
			// Coder confirms that exact stop and the binding belongs to the
			// same owner/template; running/new builds stay unknown here.
			if historyReader, ok := s.Workspaces.(WorkspaceBuildHistoryReader); ok && b != nil && b.CoderUserID == id.SubjectID &&
				b.BuildID != nil && b.TemplateVersionID == templateVersion {
				builds, herr := historyReader.WorkspaceBuildHistoryOwn(r.Context(), id.SubjectID, it.ID)
				if herr == nil {
					var stop *coder.Build
					for i := range builds {
						if stop == nil || builds[i].BuildNumber > stop.BuildNumber {
							stop = &builds[i]
						}
					}
					if stop != nil && stop.ID == buildID && stop.Transition == "stop" && stop.Status == "stopped" &&
						stop.Job.Status == "succeeded" && stop.TemplateVersionID == templateVersion &&
						stop.WorkspaceID == it.ID && stop.WorkspaceOwnerID == id.SubjectID {
						var prev *coder.Build
						for i := range builds {
							if builds[i].BuildNumber == stop.BuildNumber-1 {
								prev = &builds[i]
								break
							}
						}
						if prev != nil && prev.ID == *b.BuildID && prev.TemplateVersionID == templateVersion &&
							prev.Transition == "start" && prev.Job.Status == "succeeded" &&
							prev.WorkspaceID == it.ID && prev.WorkspaceOwnerID == id.SubjectID {
							if lease, lerr := s.Store.WorkspaceExtraLease(r.Context(), it.ID, id.SubjectID, *b.BuildID, s.now().UTC()); lerr == nil && lease != nil && lease.State == "released" {
								applyWorkspaceLease(it, lease)
							}
						}
					}
				}
			}
			continue
		}
		if it.Status == "running" {
			suggest, err := s.Store.WorkspaceGPUWait(r.Context(), b, s.now().UTC())
			if err != nil {
				s.Logger.Warn("workspace GPU wait unavailable", "err", err)
			}
			it.GPUReleaseSuggested = suggest
		}
		it.Spec = &workspaceSpec{CPUMillicores: b.Spec.CPUMillicores, MemoryBytes: b.Spec.MemoryBytes}
		if lease, err := s.Store.WorkspaceExtraLease(r.Context(), it.ID, id.SubjectID, buildID, s.now().UTC()); err == nil && lease != nil {
			applyWorkspaceLease(it, lease)
		}
	}
	writeJSON(w, http.StatusOK, list)
}

// handleWorkspaceConnections returns connection capabilities for one workspace
// owned by the verified caller.
func (s *Server) handleWorkspaceConnections(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	wsID, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	if s.Workspaces == nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable,
			"the Coder access service is not configured").WithDetail("reason", "coder_access_not_configured"))
		return
	}
	raw, err := s.Workspaces.ConnectionsOwn(r.Context(), id.SubjectID, wsID)
	if err != nil {
		s.Logger.Warn("connections failed", "err", err)
		writeErr(w, r, mapReaderError(err))
		return
	}
	if err := checkConnectionsPresence(raw); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	var conns workspaceConnections
	if err := decodeStrict(raw, &conns); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	if err := s.validateConnections(&conns, id.SubjectID, wsID); err != nil {
		writeErr(w, r, mapReaderError(err))
		return
	}
	writeJSON(w, http.StatusOK, conns)
}

var _ = json.RawMessage{}

func applyWorkspaceLease(it *workspaceSummary, lease *store.WorkspaceExtraLease) {
	it.ReservationID = &lease.ReservationID
	it.ExtraGrantID = lease.GrantID
	it.BaseGPUCards = &lease.BaseCards
	it.ExtraGPUCards = &lease.Cards
	if lease.ValidUntil != nil {
		v := lease.ValidUntil.UTC().Format(time.RFC3339)
		it.ExtraValidUntil = &v
	}
	it.ExtraState = lease.State
}
