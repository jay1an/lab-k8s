package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/coderaccess"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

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
	list, builds, err := s.readWorkspacePage(r.Context(), id.SubjectID, limit, cursor)
	if err != nil {
		s.Logger.Warn("workspace list unavailable", "err", err)
		writeErr(w, r, mapReaderError(err))
		return
	}
	s.enrichWorkspaces(r.Context(), id.SubjectID, list, builds)
	writeJSON(w, http.StatusOK, list)
}

func (s *Server) readWorkspacePage(ctx context.Context, owner uuid.UUID, limit int, cursor string) (*workspaceList, map[uuid.UUID]coderaccess.WorkspaceBuild, error) {
	var raw json.RawMessage
	var err error
	var builds map[uuid.UUID]coderaccess.WorkspaceBuild
	if reader, ok := s.Workspaces.(workspacePageReader); ok {
		raw, builds, err = reader.ListOwnWithBuilds(ctx, owner, limit, cursor)
	} else {
		raw, err = s.Workspaces.ListOwn(ctx, owner, limit, cursor)
	}
	if err != nil {
		return nil, nil, err
	}
	if err := checkWorkspaceListPresence(raw); err != nil {
		return nil, nil, err
	}
	var list workspaceList
	if err := decodeStrict(raw, &list); err != nil {
		return nil, nil, err
	}
	if err := s.validateWorkspaceList(&list, owner); err != nil {
		return nil, nil, err
	}
	if len(list.Items) > limit {
		return nil, nil, errBadUpstream
	}
	return &list, builds, nil
}

func (s *Server) pageBuild(ctx context.Context, item *workspaceSummary, builds map[uuid.UUID]coderaccess.WorkspaceBuild) (coderaccess.WorkspaceBuild, bool) {
	if b, ok := builds[item.ID]; ok {
		return b, b.OwnerID == item.OwnerID && b.WorkspaceID == item.ID && b.BuildID != uuid.Nil && b.TemplateVersionID != uuid.Nil
	}
	reader, ok := s.Workspaces.(WorkspaceBuildInfoReader)
	if !ok {
		return coderaccess.WorkspaceBuild{}, false
	}
	build, version, outdated, err := reader.WorkspaceBuildInfoOwn(ctx, item.OwnerID, item.ID)
	return coderaccess.WorkspaceBuild{BuildID: build, TemplateVersionID: version, Outdated: outdated}, err == nil && build != uuid.Nil && version != uuid.Nil
}

// Keep the verified Coder list usable when local usage or historical
// evidence is missing. Never take quota fields from the adapter.
func (s *Server) enrichWorkspaces(ctx context.Context, owner uuid.UUID, list *workspaceList, builds map[uuid.UUID]coderaccess.WorkspaceBuild) {
	ids := make([]uuid.UUID, len(list.Items))
	for i := range list.Items {
		ids[i] = list.Items[i].ID
	}
	now := s.now().UTC()
	records, err := s.Store.WorkspacePage(ctx, owner, ids, now)
	if err != nil {
		s.Logger.Warn("workspace bindings unavailable", "err", err)
	}
	for i := range list.Items {
		it := &list.Items[i]
		build, ok := s.pageBuild(ctx, it, builds)
		if !ok {
			continue
		}
		it.TemplateVersionID = &build.TemplateVersionID
		it.TemplateOutdated = build.Outdated
		record, found := records[it.ID]
		b, lease := &record.Binding, record.Lease
		if !found || b.CoderUserID != owner || b.TemplateVersionID != build.TemplateVersionID || b.BuildID == nil {
			continue
		}
		if *b.BuildID != build.BuildID {
			// The stop has a different build ID. Check history only if
			// there is a released extra grant to show for this workspace.
			if it.Status == "stopped" && lease != nil && lease.State == "released" &&
				s.confirmStoppedBuild(ctx, b, build.BuildID) {
				applyWorkspaceLease(it, lease)
			}
			continue
		}
		if it.Status == "running" {
			suggest, err := s.Store.WorkspaceGPUWait(ctx, b, now)
			if err != nil {
				s.Logger.Warn("workspace GPU wait unavailable", "err", err)
			}
			it.GPUReleaseSuggested = suggest
		}
		it.Spec = &workspaceSpec{CPUMillicores: b.Spec.CPUMillicores, MemoryBytes: b.Spec.MemoryBytes}
		if lease != nil {
			applyWorkspaceLease(it, lease)
		}
	}
}

func (s *Server) confirmStoppedBuild(ctx context.Context, b *model.WorkspaceBinding, latest uuid.UUID) bool {
	reader, ok := s.Workspaces.(WorkspaceBuildHistoryReader)
	if !ok {
		return false
	}
	history, err := reader.WorkspaceBuildHistoryOwn(ctx, b.CoderUserID, b.WorkspaceID)
	if err != nil {
		return false
	}
	return stoppedBuildPair(history, b, latest)
}

// Only the newest successful stop and its immediate predecessor can
// identify the released lease. A new start invalidates this evidence.
func stoppedBuildPair(history []coder.Build, b *model.WorkspaceBinding, latest uuid.UUID) bool {
	byNumber := make(map[int]coder.Build, len(history))
	last := 0
	for _, build := range history {
		if _, duplicate := byNumber[build.BuildNumber]; duplicate || build.BuildNumber <= 0 {
			return false
		}
		byNumber[build.BuildNumber] = build
		if build.BuildNumber > last {
			last = build.BuildNumber
		}
	}
	matches := func(build coder.Build) bool {
		return build.WorkspaceID == b.WorkspaceID && build.WorkspaceOwnerID == b.CoderUserID &&
			build.TemplateVersionID == b.TemplateVersionID && build.Job.Status == "succeeded"
	}
	stop, start := byNumber[last], byNumber[last-1]
	return last >= 2 && b.BuildID != nil && latest != uuid.Nil && latest != *b.BuildID &&
		matches(stop) && stop.ID == latest && stop.Transition == "stop" && stop.Status == "stopped" &&
		matches(start) && start.ID == *b.BuildID && start.Transition == "start"
}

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
