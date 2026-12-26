package httpapi

import (
	"context"
	"encoding/json"
	"fmt"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/coderaccess"
)

// WorkspaceAccessReader is implemented by the Coder access adapter.
type WorkspaceAccessReader interface {
	ListOwn(ctx context.Context, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, error)
	ConnectionsOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error)
}

// AgentMetadataReader is optional; production coderaccess.Client implements it
// with the same read-only official scopes as the workspace list.
type AgentMetadataReader interface {
	AgentMetadataOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error)
}

// WorkspaceBuildInfoReader is optional; it supplies the official current build
// and template version without widening the frozen workspace-list JSON.
type WorkspaceBuildInfoReader interface {
	WorkspaceBuildInfoOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (buildID, templateVersionID uuid.UUID, outdated *bool, err error)
}

// WorkspaceBuildHistoryReader confirms the build immediately preceding a stop.
type WorkspaceBuildHistoryReader interface {
	WorkspaceBuildHistoryOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) ([]coder.Build, error)
}

type WorkspaceBuildStateReader interface {
	WorkspaceBuildStateOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (buildID, templateVersionID uuid.UUID, transition, status string, err error)
}

// A page-aware adapter supplies build information separately from the
// public response. Callers without this capability still use ListOwn.
type workspacePageReader interface {
	ListOwnWithBuilds(context.Context, uuid.UUID, int, string) (json.RawMessage, map[uuid.UUID]coderaccess.WorkspaceBuild, error)
}

type workspaceSpec struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
}

type workspaceSummary struct {
	ID                  uuid.UUID      `json:"id"`
	OwnerID             uuid.UUID      `json:"owner_id"`
	OwnerName           string         `json:"owner_name"`
	Name                string         `json:"name"`
	Status              string         `json:"status"`
	AgentStatus         string         `json:"agent_status"`
	CoderURL            string         `json:"coder_url"`
	ObservedAt          string         `json:"observed_at"`
	Spec                *workspaceSpec `json:"spec,omitempty"`
	GPUReleaseSuggested bool           `json:"gpu_release_suggested,omitempty"`
	TemplateOutdated    *bool          `json:"template_outdated,omitempty"`
	TemplateVersionID   *uuid.UUID     `json:"template_version_id,omitempty"`
	ReservationID       *uuid.UUID     `json:"reservation_id,omitempty"`
	ExtraGrantID        *uuid.UUID     `json:"extra_grant_id,omitempty"`
	BaseGPUCards        *int           `json:"base_gpu_cards,omitempty"`
	ExtraGPUCards       *int           `json:"extra_gpu_cards,omitempty"`
	ExtraValidUntil     *string        `json:"extra_valid_until,omitempty"`
	ExtraState          string         `json:"extra_state,omitempty"`
}

type workspaceList struct {
	Items      []workspaceSummary `json:"items"`
	NextCursor *string            `json:"next_cursor"`
}

var (
	wsStatuses  = map[string]bool{"running": true, "starting": true, "stopping": true, "stopped": true, "failed": true, "deleting": true, "deleted": true, "unknown": true}
	agentStates = map[string]bool{"connected": true, "connecting": true, "disconnected": true, "unknown": true}
)

func checkWorkspaceListPresence(raw json.RawMessage) error {
	m, err := objectKeys(raw, "workspace list")
	if err != nil {
		return err
	}
	if err := requireKeys(m, "workspace list", "items", "next_cursor"); err != nil {
		return err
	}
	items, err := requireArray(m, "workspace list", "items")
	if err != nil {
		return err
	}
	for i, it := range items {
		o, err := objectKeys(it, fmt.Sprintf("workspace[%d]", i))
		if err != nil {
			return err
		}
		if err := requireKeys(o, "workspace", "id", "owner_id", "owner_name", "name", "status",
			"agent_status", "coder_url", "observed_at"); err != nil {
			return err
		}
	}
	return nil
}

func (s *Server) validateWorkspaceList(v *workspaceList, owner uuid.UUID) error {
	if v.Items == nil {
		return fmt.Errorf("%w: workspace items must be an array", errBadUpstream)
	}
	if len(v.Items) > 100 {
		return fmt.Errorf("%w: too many workspaces", errBadUpstream)
	}
	seen := make(map[uuid.UUID]bool, len(v.Items))
	for i := range v.Items {
		it := &v.Items[i]
		if seen[it.ID] {
			return fmt.Errorf("%w: repeated workspace ID", errBadUpstream)
		}
		seen[it.ID] = true
		if it.GPUReleaseSuggested || it.Spec != nil || it.TemplateOutdated != nil || it.TemplateVersionID != nil ||
			it.ReservationID != nil || it.ExtraGrantID != nil || it.BaseGPUCards != nil || it.ExtraGPUCards != nil ||
			it.ExtraValidUntil != nil || it.ExtraState != "" {
			return fmt.Errorf("%w: workspace details must be derived locally", errBadUpstream)
		}
		if it.OwnerID != owner {
			return fmt.Errorf("%w: foreign owner", errBadUpstream)
		}
		if it.ID == uuid.Nil || it.Name == "" || it.OwnerName == "" ||
			!wsStatuses[it.Status] || !agentStates[it.AgentStatus] || !validRFC3339(it.ObservedAt) {
			return fmt.Errorf("%w: workspace %d", errBadUpstream, i)
		}
		if err := s.validateOfficialURL(it.CoderURL); err != nil {
			return err
		}
	}
	if v.NextCursor != nil && (len(*v.NextCursor) == 0 || len(*v.NextCursor) > 1024) {
		return fmt.Errorf("%w: cursor", errBadUpstream)
	}
	return nil
}
